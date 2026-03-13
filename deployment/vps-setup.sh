#!/bin/bash
# scripts/vps-setup.sh
#
# Run ONCE on a fresh Ubuntu 22.04/24.04 VPS.
# After this script, your VPS is ready to receive deployments.
#
# Usage:
#   chmod +x vps-setup.sh
#   ./vps-setup.sh

set -e

echo "════════════════════════════════════════"
echo "  SchoolPay VPS Setup"
echo "════════════════════════════════════════"

# ── 1. System update ─────────────────────────────────────────
echo "── Updating system packages ──"
apt-get update && apt-get upgrade -y

# ── 2. Docker ────────────────────────────────────────────────
echo "── Installing Docker ──"
curl -fsSL https://get.docker.com | sh
systemctl enable docker
systemctl start docker

# Add current user to docker group (no sudo needed for docker commands)
usermod -aG docker $USER

# ── 3. Docker Compose (v2 plugin) ────────────────────────────
echo "── Docker Compose already included with Docker ──"
docker compose version

# ── 4. NGINX ─────────────────────────────────────────────────
echo "── Installing NGINX ──"
apt-get install -y nginx
systemctl enable nginx

# ── 5. Certbot (Let's Encrypt SSL) ───────────────────────────
echo "── Installing Certbot ──"
apt-get install -y certbot python3-certbot-nginx

# ── 6. Create deploy directory ───────────────────────────────
echo "── Creating deploy directory ──"
mkdir -p /home/$SUDO_USER/schoolpay
chown $SUDO_USER:$SUDO_USER /home/$SUDO_USER/schoolpay

# ── 7. Create n8n data volume directory ──────────────────────
mkdir -p /home/$SUDO_USER/schoolpay/n8n_data

# ── 8. Basic security ────────────────────────────────────────
echo "── Configuring UFW firewall ──"
ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw --force enable

echo ""
echo "════════════════════════════════════════"
echo "  Setup complete. Next steps:"
echo ""
echo "  1. Copy .env.template to /home/$USER/schoolpay/.env"
echo "     and fill in all values"
echo ""
echo "  2. Copy schoolpay.nginx.conf to"
echo "     /etc/nginx/sites-available/schoolpay.conf"
echo "     and symlink it:"
echo "     ln -s /etc/nginx/sites-available/schoolpay.conf \\"
echo "            /etc/nginx/sites-enabled/"
echo ""
echo "  3. Get SSL certificates:"
echo "     certbot --nginx -d app.schoolpay.ng \\"
echo "       -d api.schoolpay.ng \\"
echo "       -d n8n.schoolpay.ng \\"
echo "       -d pay.schoolpay.ng"
echo ""
echo "  4. Set up n8n basic auth:"
echo "     apt-get install -y apache2-utils"
echo "     htpasswd -c /etc/nginx/.htpasswd yourname"
echo ""
echo "  5. Log out and back in (docker group takes effect)"
echo ""
echo "  6. Push to main branch — GitHub Actions deploys automatically"
echo "════════════════════════════════════════"
