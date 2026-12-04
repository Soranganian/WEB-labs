FROM nginx:stable-alpine
RUN apk add --no-cache openssl
COPY default.conf /etc/nginx/conf.d/default.conf
COPY static/ /usr/share/nginx/html/
COPY --chmod=755 40-local-certificate.sh /docker-entrypoint.d/40-local-certificate.sh
