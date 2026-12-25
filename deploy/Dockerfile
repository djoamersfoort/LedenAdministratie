#
# Build image to create venv
#
FROM python:3.14-alpine AS build

COPY requirements.txt /srv/requirements.txt

RUN apk update && \
    apk add mariadb-dev zlib-dev gcc musl-dev jpeg-dev freetype-dev libffi-dev cairo-dev pango-dev cargo

RUN pip3 install --upgrade pip virtualenv && \
    virtualenv /srv/venv && source /srv/venv/bin/activate && \
    pip3 install --no-cache-dir -r /srv/requirements.txt

#
# Runtime image
#
FROM python:3.14-alpine

RUN apk update && \
    apk add nginx mariadb-connector-c zlib jpeg freetype libffi pango ttf-dejavu dumb-init

WORKDIR /srv
RUN mkdir public logs venv
RUN addgroup -S app && \
    adduser -S -G app app && \
    mkdir -p /home/app/.cache /var/lib/ledenadministratie/media /var/lib/nginx/logs /tmp/nginx/client_temp /tmp/nginx/proxy_temp /tmp/nginx/fastcgi_temp /tmp/nginx/uwsgi_temp /tmp/nginx/scgi_temp /var/cache/fontconfig && \
    chown -R app:app /home/app /srv/public /srv/logs /var/lib/ledenadministratie /var/lib/nginx/logs /tmp/nginx /var/cache/fontconfig

ENV HOME=/home/app

# Port to expose
EXPOSE 8080

# Copy venv from build image
COPY --from=build /srv/venv /srv/venv
COPY deploy/nginx.conf /etc/nginx/nginx.conf

COPY static /srv/static
COPY templates /srv/templates
COPY LedenAdministratie /srv/LedenAdministratie
COPY manage.py /srv

# Copy entrypoint script into the image
COPY deploy/docker-entrypoint.sh /
COPY deploy/jobs.sh /
USER app
ENTRYPOINT ["/docker-entrypoint.sh"]
