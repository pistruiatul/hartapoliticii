# Local development dependencies for Harta Politicii.
# Install with: brew bundle
#
# The site runs entirely in Docker (PHP 5.6 + Apache, MariaDB), so the host
# only needs a container runtime. Colima provides the Linux VM that Docker
# runs in, so Docker Desktop isn't needed.

brew "colima"          # lightweight Linux VM / container runtime for macOS
brew "docker"          # docker CLI
brew "docker-compose"  # `docker compose` plugin

# Optional: host-side mysql/mysqldump clients. Not needed, since
# `bin/db-shell` and `bin/db-import` run the client inside the db container.
# brew "mysql-client"
