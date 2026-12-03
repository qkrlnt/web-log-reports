FROM fluent/fluent-bit:5.2.1

COPY docker/fluent-bit.conf /fluent-bit/etc/fluent-bit.conf
