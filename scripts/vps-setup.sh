#!/bin/bash
# scripts/vps-setup.sh
#
# Run ONCE on a fresh schoolpay 22.04 / 24.04 VPS as root or with sudo.
# After this, the VPS is ready to receive GitHub Actions deployments.
#
# Usage:
#   chmod +x scripts/vps-setup.sh
#   sudo ./scripts/vps-setup.sh

set -e

DEPLOY_USER=${SUDO_USER:-schoolpay}
DEPLOY_DIR="/home/${DEPLOY_USER}/schoolpay"

echo "════════════════════════════════════════════"
echo "  SchoolPay VPS Setup"
echo "  Deploy user: ${DEPLOY_USER}"
echo "  Deploy dir:  ${DEPLOY_DIR}"
echo "════════════════════════════════════════════"

# ── System update ────────────────────────────────────────────
echo ""
echo "── [1/7] Updating system packages ──"
apt-get update && apt-get upgrade -y

# ── Docker ───────────────────────────────────────────────────
echo ""
echo "── [2/7] Installing Docker ──"
curl -fsSL https://get.docker.com | sh
systemctl enable docker
systemctl start docker
usermod -aG docker "${DEPLOY_USER}"
echo "Docker $(docker --version) installed"

# ── NGINX ────────────────────────────────────────────────────
echo ""
echo "── [3/7] Installing NGINX ──"
apt-get install -y nginx
systemctl enable nginx
echo "NGINX $(nginx -v 2>&1) installed"

# ── Certbot ──────────────────────────────────────────────────
echo ""
echo "── [4/7] Installing Certbot ──"
apt-get install -y certbot python3-certbot-nginx apache2-utils

# ── Deploy directory ─────────────────────────────────────────
echo ""
echo "── [5/7] Creating deploy directory ──"
mkdir -p "${DEPLOY_DIR}"
chown "${DEPLOY_USER}:${DEPLOY_USER}" "${DEPLOY_DIR}"

# ── Firewall ─────────────────────────────────────────────────
echo ""
echo "── [6/7] Configuring UFW firewall ──"
ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw --force enable
echo "UFW status:"
ufw status

# ── Useful tools ─────────────────────────────────────────────
echo ""
echo "── [7/7] Installing utilities ──"
apt-get install -y htop curl wget git

echo ""
echo "════════════════════════════════════════════"
echo "  ✅ Setup complete"
echo ""
echo "  Next steps (in order):"
echo ""
echo "  1. Log out and back in so docker group takes effect"
echo ""
echo "  2. Copy your .env to the VPS:"
echo "     scp .env.template ${DEPLOY_USER}@<vps-ip>:${DEPLOY_DIR}/.env"
echo "     ssh ${DEPLOY_USER}@<vps-ip> nano ${DEPLOY_DIR}/.env"
echo ""
echo "  3. Copy NGINX config:"
echo "     scp nginx/schoolpay.conf ${DEPLOY_USER}@<vps-ip>:/tmp/"
echo "     sudo mv /tmp/schoolpay.conf /etc/nginx/sites-available/"
echo "     sudo ln -s /etc/nginx/sites-available/schoolpay.conf \\"
echo "                /etc/nginx/sites-enabled/"
echo "     sudo nginx -t"
echo ""
echo "  4. Get SSL certificates:"
echo "     sudo certbot --nginx \\"
echo "       -d app.schoolpay.com.ng \\"
echo "       -d admin.schoolpay.com.ng \\"
echo "       -d api.schoolpay.com.ng \\"
echo "       -d n8n.schoolpay.com.ng \\"
echo "       -d pay.schoolpay.com.ng \\"
echo "       -d status.schoolpay.com.ng"
echo ""
echo "  5. Create n8n basic auth:"
echo "     sudo htpasswd -c /etc/nginx/.htpasswd yourname"
echo "     sudo nginx -t && sudo systemctl reload nginx"
echo ""
echo "  6. Add GitHub Secrets (repo → Settings → Secrets → Actions):"
echo "     DOCKERHUB_USERNAME, DOCKERHUB_TOKEN"
echo "     VPS_HOST, VPS_USER, VPS_SSH_KEY"
echo "     VPS_DEPLOY_PATH=${DEPLOY_DIR}"
echo "     VITE_API_URL=https://api.schoolpay.com.ng"
echo ""
echo "  7. Push to main — GitHub Actions does the rest."
echo "════════════════════════════════════════════"
