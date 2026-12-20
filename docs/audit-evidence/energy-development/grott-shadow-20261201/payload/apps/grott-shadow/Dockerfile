FROM sha256:5ab83e44d943e8a55c86cb3a0623cc85b52c2bfbd18d0cf1ea4573c70efb73ca
COPY . /shadow/
WORKDIR /shadow
USER 1000:1000
ENTRYPOINT ["python", "-B", "/shadow/shadow_cli.py"]
CMD ["--help"]
