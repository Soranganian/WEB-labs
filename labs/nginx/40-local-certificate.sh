#!/bin/sh
set -eu

cd /etc/nginx/tls
if [ ! -s localhost.crt ] || [ ! -s localhost.key ]; then
    umask 077
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
        -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
        -keyout localhost.key -out localhost.crt
fi
