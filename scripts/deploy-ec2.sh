#!/bin/bash
# Deploy Instagram Automation to EC2
# Run this INSIDE the EC2 instance after SSH connection

set -e

echo "=== Instagram Automation EC2 Deployment ==="

# Step 1: System update
echo "📦 Updating system packages..."
sudo apt update && sudo apt upgrade -y

# Step 2: Install dependencies
echo "📦 Installing Python + dependencies..."
sudo apt install -y python3-pip python3-venv git curl

# Step 3: Clone repo (if not already done)
if [ ! -d "/home/ubuntu/instautomation" ]; then
    echo "📥 Cloning repository..."
    cd /home/ubuntu
    git clone https://github.com/mahisamm/instautomation.git
else
    echo "✓ Repository already exists"
fi

cd /home/ubuntu/instautomation

# Step 4: Create Python venv
echo "🐍 Setting up Python virtual environment..."
python3 -m venv venv
source venv/bin/activate

# Step 5: Install Python requirements
echo "📦 Installing Python packages..."
pip install --upgrade pip
pip install -r requirements.txt

# Step 6: Check for .env file
echo ""
echo "⚠️  NEXT STEP: Add your .env secrets"
echo ""
if [ ! -f ".env" ]; then
    echo "📝 Creating .env file (copy .env.example)..."
    cp .env.example .env
    echo "✗ IMPORTANT: Edit .env with your actual credentials:"
    echo "  nano /home/ubuntu/instautomation/.env"
    echo ""
    echo "Required:"
    echo "  - ANTHROPIC_API_KEY"
    echo "  - IG_USER_ID"
    echo "  - IG_LONG_LIVED_TOKEN"
    echo "  - TWILIO_ACCOUNT_SID"
    echo "  - TWILIO_AUTH_TOKEN"
    echo "  - CREATOR_WHATSAPP_TO"
    echo "  - GOOGLE_CREDENTIALS_PATH (or upload secrets/credentials.json)"
    exit 1
else
    echo "✓ .env file exists"
fi

# Step 7: Test imports
echo "🧪 Testing Python imports..."
python3 -c "import anthropic; import src.orchestrator; print('✓ Imports OK')" || {
    echo "✗ Import test failed"
    exit 1
}

# Step 8: Create systemd service
echo "⚙️  Creating systemd service..."
sudo tee /etc/systemd/system/instagram-automation.service > /dev/null <<EOF
[Unit]
Description=Instagram Automation Daemon
After=network.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/instautomation
Environment="PATH=/home/ubuntu/instautomation/venv/bin"
Environment="PYTHONUNBUFFERED=1"
ExecStart=/home/ubuntu/instautomation/venv/bin/python3 main.py --daemon
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

# Step 9: Enable service
echo "🚀 Enabling systemd service..."
sudo systemctl daemon-reload
sudo systemctl enable instagram-automation

echo ""
echo "=== Deployment Complete ==="
echo ""
echo "Next steps:"
echo "1. Edit .env with your secrets:"
echo "   nano /home/ubuntu/instautomation/.env"
echo ""
echo "2. Start the service:"
echo "   sudo systemctl start instagram-automation"
echo ""
echo "3. Check status:"
echo "   sudo systemctl status instagram-automation"
echo ""
echo "4. View logs:"
echo "   sudo journalctl -u instagram-automation -f"
echo ""
