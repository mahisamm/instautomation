# AWS EC2 Deployment Guide

## Step 1: Push code to GitHub

```bash
cd "c:\Users\mahendhar\OneDrive\Desktop\instagram automation"
git remote add origin https://github.com/mahisamm/instautomation.git
git branch -M main
git push -u origin main
```

When prompted for password, use GitHub personal access token (not your password):
- Go to GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic)
- Create new token with `repo` scope
- Paste as password

---

## Step 2: Launch EC2 Instance via AWS Console

1. Go to AWS Console → EC2 → Instances → Launch Instances
2. **Name:** `instagram-automation`
3. **AMI:** Ubuntu 22.04 LTS (free tier eligible)
4. **Instance Type:** t2.micro (free tier)
5. **Key Pair:** Create new → `instagram-automation.pem` (save this file safely!)
6. **Network:** Default VPC
7. **Security Group:** Create new
   - Allow SSH (22) from your IP
   - Allow HTTP (80) from anywhere (for Twilio webhook)
   - Allow HTTPS (443) from anywhere
8. **Storage:** 20GB gp2 (free tier)
9. Click **Launch Instances**

Wait 2-3 min for instance to start. Note the **Public IPv4** address.

---

## Step 3: Connect to Instance

```bash
# Change permissions on key file
chmod 400 instagram-automation.pem

# SSH in
ssh -i instagram-automation.pem ubuntu@<PUBLIC_IP>
```

Replace `<PUBLIC_IP>` with the IPv4 address from console.

---

## Step 4: Deploy Code on Instance

Run this inside the EC2 instance:

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install Python + deps
sudo apt install -y python3-pip python3-venv git

# Clone repo
cd /home/ubuntu
git clone https://github.com/mahisamm/instautomation.git
cd instautomation

# Create venv
python3 -m venv venv
source venv/bin/activate

# Install Python deps
pip install -r requirements.txt
```

---

## Step 5: Set Environment Variables

```bash
# Create .env file (copy from .env.example, add your secrets)
cp .env.example .env
nano .env
```

Add your actual secrets:
- `ANTHROPIC_API_KEY`
- `TWILIO_ACCOUNT_SID`
- `TWILIO_AUTH_TOKEN`
- `IG_USER_ID`
- `IG_LONG_LIVED_TOKEN`
- All other required env vars

Save (Ctrl+X, Y, Enter)

---

## Step 6: Create Systemd Service

```bash
# Create service file
sudo nano /etc/systemd/system/instagram-automation.service
```

Paste this:

```ini
[Unit]
Description=Instagram Automation Daemon
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/instautomation
Environment="PATH=/home/ubuntu/instautomation/venv/bin"
ExecStart=/home/ubuntu/instautomation/venv/bin/python3 main.py --daemon
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Save (Ctrl+X, Y, Enter)

---

## Step 7: Enable & Start Service

```bash
# Reload systemd
sudo systemctl daemon-reload

# Enable (auto-start on reboot)
sudo systemctl enable instagram-automation

# Start now
sudo systemctl start instagram-automation

# Check status
sudo systemctl status instagram-automation

# View logs
sudo journalctl -u instagram-automation -f
```

---

## Step 8: Configure Twilio Webhook

In Twilio console, update WhatsApp webhook URL:
- Old: `http://localhost:8080/webhook/twilio`
- New: `http://<PUBLIC_IP>:8080/webhook/twilio`

(Replace `<PUBLIC_IP>` with EC2 instance's public IPv4)

---

## Monitoring

View logs:
```bash
sudo journalctl -u instagram-automation -f
```

Restart service:
```bash
sudo systemctl restart instagram-automation
```

Stop service:
```bash
sudo systemctl stop instagram-automation
```

---

## Cost

- Year 1: Free (t2.micro + 750 hrs/month = 24/7 covered)
- Year 2+: ~$8-10/month
- Storage: Included in free tier (20GB)
- Bandwidth: Minimal cost for IG API calls

---

## Security Notes

- `.env` file is secret — don't commit to GitHub
- Key file `instagram-automation.pem` — keep safe, don't share
- Security group: Restrict SSH to your IP only (not 0.0.0.0)
- Regularly update packages: `sudo apt update && sudo apt upgrade`
