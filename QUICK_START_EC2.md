# Quick Start: Deploy to EC2 in 5 Steps

## 1️⃣ Push Code to GitHub (Local Machine)

```bash
cd "c:\Users\mahendhar\OneDrive\Desktop\instagram automation"

# Set remote
git remote add origin https://github.com/mahisamm/instautomation.git
git branch -M main

# Push
git push -u origin main
```

When prompted: use GitHub **personal access token** (Settings → Developer settings → Personal access tokens)

---

## 2️⃣ Create EC2 Instance (AWS Console)

Go to **AWS Console** → **EC2** → **Launch Instances**

- **Name:** `instagram-automation`
- **AMI:** Ubuntu 22.04 LTS (free tier)
- **Instance Type:** t2.micro (free tier)
- **Key Pair:** Create new → Save `instagram-automation.pem`
- **Security Group:** New group, allow:
  - SSH (22) from your IP
  - HTTP (80) from 0.0.0.0/0
  - HTTPS (443) from 0.0.0.0/0

Click **Launch** → Wait 2 min → Copy **Public IPv4** address

---

## 3️⃣ Connect & Deploy (SSH from Local Machine)

```bash
# Change key permissions
chmod 400 instagram-automation.pem

# SSH into instance
ssh -i instagram-automation.pem ubuntu@<PUBLIC_IP>
# Replace <PUBLIC_IP> with actual IP from AWS console
```

Then inside the instance:

```bash
# Download & run deployment script
curl -fsSL https://raw.githubusercontent.com/mahisamm/instautomation/main/scripts/deploy-ec2.sh | bash

# OR if the above doesn't work, do manually:
git clone https://github.com/mahisamm/instautomation.git
cd instautomation
bash scripts/deploy-ec2.sh
```

---

## 4️⃣ Add Your Secrets

```bash
# Still inside EC2 instance
nano /home/ubuntu/instautomation/.env
```

Update these values:
- `ANTHROPIC_API_KEY=sk-ant-...`
- `IG_USER_ID=...`
- `IG_LONG_LIVED_TOKEN=...`
- `TWILIO_ACCOUNT_SID=...`
- `TWILIO_AUTH_TOKEN=...` (use new token after rotation!)
- `CREATOR_WHATSAPP_TO=whatsapp:+...`
- `GOOGLE_CREDENTIALS_PATH=secrets/credentials.json`

For Google Drive credentials: Upload the `secrets/credentials.json` file to EC2:

```bash
# From local machine (NOT in EC2 instance)
scp -i instagram-automation.pem secrets/credentials.json ubuntu@<PUBLIC_IP>:/home/ubuntu/instautomation/secrets/
```

Save .env (Ctrl+X, Y, Enter)

---

## 5️⃣ Start & Monitor

Still inside EC2:

```bash
# Start the daemon
sudo systemctl start instagram-automation

# Check it's running
sudo systemctl status instagram-automation

# Watch logs in real-time
sudo journalctl -u instagram-automation -f
```

Should see:
```
daemon up; webhook on :5000
```

---

## Update Twilio Webhook

In Twilio console, update WhatsApp webhook to:
```
http://<PUBLIC_IP>:5000/webhook/twilio
```

Replace `<PUBLIC_IP>` with EC2 instance's public IPv4 address.

---

## Done! 🎉

Your automation now runs 24/7 on AWS EC2.

**Monitoring:**
```bash
# View logs anytime
ssh -i instagram-automation.pem ubuntu@<PUBLIC_IP>
sudo journalctl -u instagram-automation -f
```

**Restart if needed:**
```bash
sudo systemctl restart instagram-automation
```

**Cost:** Free for 12 months (t2.micro + 750 hrs/month), then ~$8-10/month.
