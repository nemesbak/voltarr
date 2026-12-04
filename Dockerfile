FROM alpine:3.21
LABEL org.opencontainers.image.title="Voltarr" \
      org.opencontainers.image.description="Tiny, good-looking UPS monitor on top of NUT: USB auto-detect, history, events, battery test, notifications." \
      org.opencontainers.image.source="https://github.com/nemesbak/voltarr" \
      org.opencontainers.image.licenses="MIT"
# nut-scanner dlopens the unversioned libusb-1.0.so (only shipped by -dev), so link it
RUN apk add --no-cache nut libusb python3 tini tzdata \
 && ln -sf libusb-1.0.so.0 /usr/lib/libusb-1.0.so \
 && mkdir -p /config /run/nut /var/state/ups
COPY app /app
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENV WEB_PORT=8095 UPS_NAME=ups DEVICE_NAME=Server TZ=UTC
EXPOSE 8095 3493
VOLUME /config
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD wget -qO- http://127.0.0.1:${WEB_PORT}/health >/dev/null || exit 1
ENTRYPOINT ["/sbin/tini", "--", "/entrypoint.sh"]
