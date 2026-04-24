#!/usr/bin/env python3
# LHVM.py - KVM VPS Manager for Discord
import discord
from discord.ext import commands
import asyncio
import subprocess
import json
from datetime import datetime
import logging
import os
import random
import sqlite3

# ============================================
# CONFIGURATION
# ============================================
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN', '')
BOT_NAME = "LHVM"
PREFIX = "!"
YOUR_SERVER_IP = os.getenv('YOUR_SERVER_IP', '127.0.0.1')
MAIN_ADMIN_ID = int(os.getenv('MAIN_ADMIN_ID', '0'))
KVM_STORAGE_PATH = '/var/lib/libvirt/images'

# Colors
class Colors:
    PRIMARY = 0x6C63FF
    SUCCESS = 0x00E5A0
    ERROR = 0xFF3366
    INFO = 0x00B4D8

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(name)s: %(message)s')
logger = logging.getLogger('lhvm_bot')

# Database
def init_db():
    conn = sqlite3.connect('/opt/lhvm/vps.db')
    conn.execute('''CREATE TABLE IF NOT EXISTS vps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        vm_name TEXT UNIQUE NOT NULL,
        ram INTEGER, cpu INTEGER, disk INTEGER,
        os TEXT, status TEXT, created_at TEXT
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS admins (user_id TEXT PRIMARY KEY)''')
    conn.commit()
    conn.close()

init_db()

# ============================================
# KVM COMMANDS
# ============================================
async def run_cmd(cmd: str, timeout=120):
    proc = await asyncio.create_subprocess_shell(
        cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise Exception("Command timed out")
    if proc.returncode != 0:
        raise Exception(stderr.decode().strip() or "Command failed")
    return stdout.decode().strip()

async def setup_kvm_host():
    """Install KVM on the host"""
    await run_cmd("apt update -y")
    await run_cmd("apt install -y qemu-kvm libvirt-daemon-system libvirt-clients bridge-utils virtinst virt-viewer cloud-image-utils wget curl")
    await run_cmd("systemctl enable libvirtd")
    await run_cmd("systemctl start libvirtd")
    await run_cmd("mkdir -p /var/lib/libvirt/images")
    
    # Download base image
    if not os.path.exists('/var/lib/libvirt/images/ubuntu-22.04-base.qcow2'):
        await run_cmd("wget -O /var/lib/libvirt/images/ubuntu-22.04-base.qcow2 https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img")
    return True

async def create_vm(vm_name: str, ram_gb: int, cpu: int, disk_gb: int):
    ram_mb = ram_gb * 1024
    img_path = f"{KVM_STORAGE_PATH}/{vm_name}.qcow2"
    base_img = f"{KVM_STORAGE_PATH}/ubuntu-22.04-base.qcow2"
    
    # Create disk
    await run_cmd(f"qemu-img create -f qcow2 -b {base_img} -F qcow2 {img_path} {disk_gb}G")
    
    # Cloud-init
    user_data = f"""#cloud-config
users:
  - name: root
    lock_passwd: false
    ssh_pwauth: true
password: root
chpasswd:
  expire: False
disable_root: false
runcmd:
  - systemctl enable ssh
  - systemctl start ssh
"""
    with open(f"/tmp/{vm_name}-user-data", "w") as f:
        f.write(user_data)
    await run_cmd(f"cloud-localds {KVM_STORAGE_PATH}/{vm_name}-seed.qcow2 /tmp/{vm_name}-user-data")
    
    # VM XML
    xml = f"""<domain type='kvm'>
  <name>{vm_name}</name>
  <memory unit='MiB'>{ram_mb}</memory>
  <currentMemory unit='MiB'>{ram_mb}</currentMemory>
  <vcpu placement='static'>{cpu}</vcpu>
  <os><type arch='x86_64' machine='pc-q35-7.2'>hvm</type><boot dev='hd'/></os>
  <features><acpi/><apic/></features>
  <cpu mode='host-passthrough' check='none'>
    <topology sockets='1' cores='{cpu}' threads='1'/>
  </cpu>
  <devices>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2'/>
      <source file='{img_path}'/>
      <target dev='vda' bus='virtio'/>
    </disk>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2'/>
      <source file='{KVM_STORAGE_PATH}/{vm_name}-seed.qcow2'/>
      <target dev='vdb' bus='virtio'/>
    </disk>
    <interface type='network'>
      <source network='default'/>
      <model type='virtio'/>
    </interface>
    <graphics type='vnc' port='-1' autoport='yes' listen='0.0.0.0'/>
    <console type='pty'/>
  </devices>
</domain>"""
    with open(f"/tmp/{vm_name}.xml", "w") as f:
        f.write(xml)
    
    await run_cmd(f"virsh define /tmp/{vm_name}.xml")
    await run_cmd(f"virsh start {vm_name}")
    await asyncio.sleep(5)
    return True

async def delete_vm(vm_name: str):
    await run_cmd(f"virsh destroy {vm_name} 2>/dev/null || true")
    await run_cmd(f"virsh undefine {vm_name} --remove-all-storage --nvram")
    for f in [f"{KVM_STORAGE_PATH}/{vm_name}.qcow2", f"{KVM_STORAGE_PATH}/{vm_name}-seed.qcow2"]:
        if os.path.exists(f):
            os.remove(f)

async def start_vm(vm_name: str):
    await run_cmd(f"virsh start {vm_name}")

async def stop_vm(vm_name: str):
    await run_cmd(f"virsh shutdown {vm_name} 2>/dev/null || virsh destroy {vm_name}")

async def get_vm_status(vm_name: str) -> str:
    try:
        out = await run_cmd(f"virsh domstate {vm_name}")
        return out.strip().lower()
    except:
        return "unknown"

async def get_vnc_port(vm_name: str) -> int:
    try:
        out = await run_cmd(f"virsh domdisplay {vm_name}")
        if 'vnc' in out:
            port = out.split(':')[-1]
            return 5900 + int(port)
    except:
        pass
    return 0

async def list_vms() -> list:
    out = await run_cmd("virsh list --all --name")
    return [n for n in out.split('\n') if n.strip()]

# ============================================
# DISCORD BOT
# ============================================
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
bot = commands.Bot(command_prefix=PREFIX, intents=intents, help_command=None)

def embed(title, desc="", color=Colors.PRIMARY):
    e = discord.Embed(title=title, description=desc[:2000], color=color)
    e.set_footer(text=f"{BOT_NAME} ⚡ {datetime.now().strftime('%H:%M')}")
    return e

# ============================================
# COMMANDS
# ============================================
@bot.event
async def on_ready():
    logger.info(f'{bot.user} is online!')
    await bot.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name="KVM VPS"))

def is_admin():
    async def predicate(ctx):
        if str(ctx.author.id) == str(MAIN_ADMIN_ID):
            return True
        raise commands.CheckFailure("❌ Only admin can use this!")
    return commands.check(predicate)

@bot.command(name='setup-kvm')
@is_admin()
async def setup_kvm(ctx):
    """Install KVM on host"""
    msg = await ctx.send(embed=embed("🔧 Setting up KVM", "Installing... please wait (2-3 minutes)"))
    try:
        await setup_kvm_host()
        await msg.edit(embed=embed("✅ KVM Setup Complete!", "Your VPS is now ready to create VMs!\nUse `!create 2 2 20 @user`", Colors.SUCCESS))
    except Exception as e:
        await msg.edit(embed=embed("❌ Setup Failed", str(e), Colors.ERROR))

@bot.command(name='create')
@is_admin()
async def create_vps(ctx, ram: int, cpu: int, disk: int, user: discord.Member):
    """Create new VPS: !create 2 2 20 @user"""
    if ram <= 0 or cpu <= 0 or disk <= 0:
        await ctx.send(embed=embed("❌ Invalid specs", "RAM, CPU, Disk must be positive", Colors.ERROR))
        return
    
    vm_name = f"vps-{user.id}-{random.randint(1000, 9999)}"
    msg = await ctx.send(embed=embed("🖥️ Creating VPS", f"Creating for {user.mention}..."))
    
    try:
        await create_vm(vm_name, ram, cpu, disk)
        vnc_port = await get_vnc_port(vm_name)
        
        # Save to DB
        conn = sqlite3.connect('/opt/lhvm/vps.db')
        conn.execute("INSERT INTO vps (user_id, vm_name, ram, cpu, disk, os, status, created_at) VALUES (?,?,?,?,?,?,?,?)",
                     (str(user.id), vm_name, ram, cpu, disk, "ubuntu:22.04", "running", datetime.now().isoformat()))
        conn.commit()
        conn.close()
        
        result = embed("✅ VPS Created!", "", Colors.SUCCESS)
        result.add_field(name="📦 VM Name", value=f"`{vm_name}`", inline=True)
        result.add_field(name="💾 Specs", value=f"{ram}GB RAM | {cpu} vCPU | {disk}GB", inline=True)
        result.add_field(name="🔌 VNC Access", value=f"`{YOUR_SERVER_IP}:{vnc_port}`", inline=False)
        result.add_field(name="🔑 Login", value="Username: `root` | Password: `root`", inline=False)
        await msg.edit(embed=result)
        
        # DM user
        try:
            dm = embed("🎉 Your VPS is Ready!", f"**VM:** `{vm_name}`\n**VNC:** `{YOUR_SERVER_IP}:{vnc_port}`\n**Pass:** `root`")
            await user.send(embed=dm)
        except:
            pass
    except Exception as e:
        await msg.edit(embed=embed("❌ Creation Failed", str(e), Colors.ERROR))

@bot.command(name='start')
async def start_vps(ctx, vm_name: str):
    """Start a VPS: !start vm-name"""
    try:
        await start_vm(vm_name)
        await ctx.send(embed=embed("▶️ VPS Started", f"`{vm_name}` is now running", Colors.SUCCESS))
    except Exception as e:
        await ctx.send(embed=embed("❌ Start Failed", str(e), Colors.ERROR))

@bot.command(name='stop')
async def stop_vps(ctx, vm_name: str):
    """Stop a VPS: !stop vm-name"""
    try:
        await stop_vm(vm_name)
        await ctx.send(embed=embed("⏹️ VPS Stopped", f"`{vm_name}` has been stopped", Colors.SUCCESS))
    except Exception as e:
        await ctx.send(embed=embed("❌ Stop Failed", str(e), Colors.ERROR))

@bot.command(name='delete')
@is_admin()
async def delete_vps(ctx, vm_name: str):
    """Delete VPS: !delete vm-name"""
    msg = await ctx.send(embed=embed("🗑️ Deleting VPS", f"Deleting `{vm_name}`..."))
    try:
        await delete_vm(vm_name)
        conn = sqlite3.connect('/opt/lhvm/vps.db')
        conn.execute("DELETE FROM vps WHERE vm_name=?", (vm_name,))
        conn.commit()
        conn.close()
        await msg.edit(embed=embed("✅ VPS Deleted", f"`{vm_name}` has been deleted", Colors.SUCCESS))
    except Exception as e:
        await msg.edit(embed=embed("❌ Delete Failed", str(e), Colors.ERROR))

@bot.command(name='vnc')
async def get_vnc(ctx, vm_name: str):
    """Get VNC access: !vnc vm-name"""
    try:
        port = await get_vnc_port(vm_name)
        if port:
            await ctx.send(embed=embed("🔌 VNC Access", f"**VM:** `{vm_name}`\n**Address:** `{YOUR_SERVER_IP}:{port}`\n**Password:** `root`"))
        else:
            await ctx.send(embed=embed("❌ VNC Not Found", "VM might be stopped", Colors.ERROR))
    except Exception as e:
        await ctx.send(embed=embed("❌ Error", str(e), Colors.ERROR))

@bot.command(name='list')
@is_admin()
async def list_all_vms(ctx):
    """List all VMs"""
    try:
        vms = await list_vms()
        embed_msg = embed("📋 All VMs", f"Total: {len(vms)}")
        if vms:
            embed_msg.add_field(name="VM List", value="\n".join([f"• `{v}`" for v in vms[:20]]), inline=False)
        else:
            embed_msg.add_field(name="No VMs", value="Create one with `!create`", inline=False)
        await ctx.send(embed=embed_msg)
    except Exception as e:
        await ctx.send(embed=embed("❌ Error", str(e), Colors.ERROR))

@bot.command(name='myvps')
async def my_vps(ctx):
    """List your VPS"""
    conn = sqlite3.connect('/opt/lhvm/vps.db')
    cur = conn.cursor()
    cur.execute("SELECT vm_name, ram, cpu, disk, status FROM vps WHERE user_id=?", (str(ctx.author.id),))
    rows = cur.fetchall()
    conn.close()
    
    if not rows:
        await ctx.send(embed=embed("📭 No VPS", "You don't have any VPS. Ask admin to create one!"))
        return
    
    embed_msg = embed(f"🖥️ {ctx.author.name}'s VPS", f"You have {len(rows)} VPS(s)")
    for row in rows:
        embed_msg.add_field(name=f"`{row[0]}`", value=f"{row[1]}GB RAM | {row[2]} vCPU | {row[3]}GB | Status: {row[4]}", inline=False)
    await ctx.send(embed=embed_msg)

@bot.command(name='help')
async def help_cmd(ctx):
    """Show help"""
    embed_msg = embed("📚 LHVM Commands", f"**Prefix:** `{PREFIX}`")
    embed_msg.add_field(name="🖥️ User Commands", value="`!myvps` - Your VPS\n`!start <name>` - Start VPS\n`!stop <name>` - Stop VPS\n`!vnc <name>` - Get VNC access", inline=False)
    embed_msg.add_field(name="👑 Admin Commands", value="`!setup-kvm` - Install KVM\n`!create <ram> <cpu> <disk> @user` - Create VPS\n`!delete <name>` - Delete VPS\n`!list` - All VMs", inline=False)
    await ctx.send(embed=embed_msg)

# ============================================
# RUN BOT
# ============================================
if __name__ == "__main__":
    if DISCORD_TOKEN and DISCORD_TOKEN != '':
        bot.run(DISCORD_TOKEN)
    else:
        logger.error("No DISCORD_TOKEN found!")
