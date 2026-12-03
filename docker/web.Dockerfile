FROM nginx:stable-alpine

COPY docker/default.conf /etc/nginx/conf.d/default.conf
COPY web/ /usr/share/nginx/html/
