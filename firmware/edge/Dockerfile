ARG IDF_VERSION=v6.1-rc1
FROM espressif/idf:${IDF_VERSION}

WORKDIR /project

ENTRYPOINT ["/opt/esp/entrypoint.sh"]
CMD ["idf.py", "build"]
