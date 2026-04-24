#!/bin/bash

# LHVM One-Click Installer
# Run: bash install.sh

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

clear

echo -e "${CYAN}"
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║                                                              ║"
echo "║     ██╗  ██╗██╗  ██╗██╗   ██╗███╗   ███╗                   ║"
echo "║     ██║  ██║██║  ██║██║   ██║████╗ ████║                   ║"
echo "║     ███████║██║  ██║██║   ██║██╔████╔██║                   ║"
echo "║     ██╔══██║██║  ██║██║   ██║██║╚██╔╝██║                   ║"
echo "║     ██║  ██║███████║╚██████╔╝██║ ╚═╝ ██║                   ║"
echo "║     ╚═╝  ╚═╝╚══════╝ ╚═════╝ ╚═╝     ╚═╝                   ║"
echo "║                                                              ║"
echo "║         LHVM - KVM VPS MANAGER FOR DISCORD                  ║"
echo "║                   ONE-CLICK INSTALLER                       ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo -e "${NC}"

echo ""
echo -e "${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""

# Step 1: Discord Bot Token
echo -e "${BLUE}📌 Step 1: Enter your Discord Bot Token${NC}"
echo -e "${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "1. Go to ${CYAN}https://discord.com/developers/applications${NC}"
echo -e "2. Create App → Bot → Copy Token"
echo ""
read -p "$(echo -e ${GREEN}👉 Bot Token: ${NC})" DISCORD_TOKEN

if [ -z "$DISCORD_TOKEN" ]; then
    echo -e "${RED}❌ Token required!${NC}"
    exit 1
fi

echo ""

# Step 2: Discord User ID (Main Admin)
echo -e "${BLUE}📌 Step 2: Enter your Discord User ID${NC}"
echo -e "${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "Discord Settings → Advanced → Developer Mode ON"
echo -e "Right-click your name → Copy User ID"
echo ""
read -p "$(echo -e ${GREEN}👉 Your User ID: ${NC})" USER_ID

if [ -z "$USER_ID" ]; then
    echo -e "${RED}❌ User ID required!${NC}"
    exit 1
fi

echo ""

# Step 3: Server IP
echo -e "${BLUE}📌 Step 3: Server IP Address${NC}"
echo -e "${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
SERVER_IP=$(curl -s ifconfig.me 2>/dev/null || echo "127.0.0.1")
echo -e "Detected IP: ${CYAN}$SERVER_IP${NC}"
read -p "$(echo -e ${GREEN}👉 Use this IP? (Y/n): ${NC})" use_ip
if [[ "$use_ip" == "n" || "$use_ip" == "N" ]]; then
    read -p "Enter your server IP: " SERVER_IP
fi

echo ""
echo -e "${GREEN}✅ Configuration complete!${NC}"
echo ""
echo -e "${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${BLUE}📦 Installing LHVM...${NC}"
echo -e "${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""

# Create directory
mkdir -p /opt/lhvm
cd /opt/lhvm

# Save bot file
echo -e "${CYAN}📝 Saving bot file...${NC}"
cat > /opt/lhvm/LHVM.py << 'BOTEOF'
[PUT THE ENTIRE BOT CODE FROM PART 1 HERE]
BOTEOF

# Update the bot file with token and IDs from user input
sed -i "s/DISCORD_TOKEN = os.getenv('DISCORD_TOKEN', '')/DISCORD_TOKEN = os.getenv('DISCORD_TOKEN', '$DISCORD_TOKEN')/" /opt/lhvm/LHVM.py
sed -i "s/MAIN_ADMIN_ID = int(os.getenv('MAIN_ADMIN_ID', '0'))/MAIN_ADMIN_ID = int(os.getenv('MAIN_ADMIN_ID', '$USER_ID'))/" /opt/lhvm/LHVM.py
sed -i "s/YOUR_SERVER_IP = os.getenv('YOUR_SERVER_IP', '127.0.0.1')/YOUR_SERVER_IP = os.getenv('YOUR_SERVER_IP', '$SERVER_IP')/" /opt/lhvm/LHVM.py

echo -e "${CYAN}📦 Installing dependencies...${NC}"

# Detect OS and install
if command -v apt &>/dev/null; then
    apt update -y
    apt install -y qemu-kvm libvirt-daemon-system libvirt-clients bridge-utils virtinst virt-viewer cloud-image-utils wget curl python3 python3-pip
elif command -v yum &>/dev/null; then
    yum install -y epel-release
    yum install -y qemu-kvm libvirt libvirt-python libguestfs-tools virt-install wget curl python3 python3-pip
elif command -v dnf &>/dev/null; then
    dnf install -y qemu-kvm libvirt libvirt-python libguestfs-tools virt-install wget curl python3 python3-pip
else
    echo -e "${RED}❌ Unsupported OS${NC}"
    exit 1
fi

# Start libvirt
systemctl enable libvirtd
systemctl start libvirtd

# Create storage
mkdir -p /var/lib/libvirt/images

# Install Python packages
pip3 install discord.py --break-system-packages 2>/dev/null || pip3 install discord.py

# Download base image
if [ ! -f /var/lib/libvirt/images/ubuntu-22.04-base.qcow2 ]; then
    echo -e "${CYAN}📥 Downloading Ubuntu 22.04 base image...${NC}"
    wget -O /var/lib/libvirt/images/ubuntu-22.04-base.qcow2 https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img
fi

# Create systemd service
echo -e "${CYAN}🔧 Creating systemd service...${NC}"
cat > /etc/systemd/system/lhvm.service << EOF
[Unit]
Description=LHVM - KVM VPS Manager
After=network.target libvirtd.service

[Service]
Type=simple
User=root
WorkingDirectory=/opt/lhvm
ExecStart=/usr/bin/python3 /opt/lhvm/LHVM.py
Restart=always
RestartSec=10
Environment="DISCORD_TOKEN=$DISCORD_TOKEN"
Environment="MAIN_ADMIN_ID=$USER_ID"
Environment="YOUR_SERVER_IP=$SERVER_IP"

[Install]
WantedBy=multi-user.target
EOF

# Make bot executable
chmod +x /opt/lhvm/LHVM.py

# Start service
systemctl daemon-reload
systemctl enable lhvm
systemctl start lhvm

echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}✅✅✅ LHVM INSTALLATION COMPLETE! ✅✅✅${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo -e "${CYAN}📊 Bot Status:${NC}"
systemctl status lhvm --no-pager
echo ""
echo -e "${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}🎮 NEXT STEPS:${NC}"
echo -e "${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo -e "1️⃣ ${CYAN}Invite bot to Discord:${NC}"
echo -e "   https://discord.com/oauth2/authorize?client_id=YOUR_BOT_ID&permissions=8&scope=bot"
echo ""
echo -e "2️⃣ ${CYAN}Run these commands in Discord:${NC}"
echo -e "   ${GREEN}!setup-kvm${NC} - First time setup"
echo -e "   ${GREEN}!create 2 2 20 @user${NC} - Create VPS"
echo -e "   ${GREEN}!myvps${NC} - Your VPS list"
echo ""
echo -e "3️⃣ ${CYAN}Useful commands:${NC}"
echo -e "   ${GREEN}systemctl status lhvm${NC} - Bot status"
echo -e "   ${GREEN}journalctl -u lhvm -f${NC} - Live logs"
echo -e "   ${GREEN}systemctl restart lhvm${NC} - Restart bot"
echo ""
echo -e "${YELLOW}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
