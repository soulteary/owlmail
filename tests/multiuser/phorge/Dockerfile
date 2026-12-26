FROM php:8.5.12-cli-alpine@sha256:1ff5b45922ab30f418447c6089dbe2eba5f01e0b2742863d0327ac349305d70f
RUN docker-php-ext-install -j2 mysqli pcntl \
 && printf 'opcache.jit=disable\nopcache.jit_buffer_size=0\ndate.timezone=UTC\nmemory_limit=512M\n' >/usr/local/etc/php/conf.d/lab.ini
WORKDIR /srv/phorge
COPY source/ ./
COPY lab/ /lab/
RUN chmod 0555 /lab/control
USER 10001:10001
CMD ["/lab/control", "storage"]
