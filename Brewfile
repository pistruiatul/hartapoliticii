# Local development dependencies for Harta Politicii.
# Install with: brew bundle
#
# The site runs entirely in Docker (PHP 5.6 + Apache, MariaDB), so the host
# only needs a container runtime. Colima provides the Linux VM that Docker
# runs in, so Docker Desktop isn't needed.

brew "colima"          # lightweight Linux VM / container runtime for macOS
brew "docker"          # docker CLI
brew "docker-compose"  # `docker compose` plugin
brew "docker-buildx"   # multi-arch builds (`linux/amd64` ECR prod image on Apple Silicon)

# AWS deployment and infrastructure-as-code (infra/, docs/aws-deployment.md).
brew "node"                      # Node.js (>= 20) for AWS CDK
brew "awscli"                    # AWS CLI v2
cask "session-manager-plugin"    # SSM Session Manager plugin (SSH-less EC2 access)

# Optional: host-side mysql/mysqldump clients. Not needed, since
# `bin/db-shell` and `bin/db-import` run the client inside the db container.
# brew "mysql-client"
