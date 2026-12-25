#!/bin/bash
# Runs inside the diveraak/jpeg_ai container with the reference-software repo mounted at /repo.
# Normalises line endings and builds the entropy-coding libraries (the image's copies are stale).
set -e
source /root/miniconda3/bin/activate jpeg_ai_vm
python -c "import sys, torch, numpy; print('ENV python', sys.version.split()[0], 'torch', torch.__version__, 'numpy', numpy.__version__, 'cuda', torch.cuda.is_available())"
cd /repo
# A Windows checkout has CRLF line endings, which bash and make cannot run.
find scripts src -type f \( -name '*.sh' -o -name Makefile \) -exec sed -i 's/\r$//' {} +
(cd src/codec/entropy_coding/cpp_exts/mans && make)
(cd src/codec/entropy_coding/cpp_exts/direct && make)
find src/codec/entropy_coding/cpp_exts -name '*.so' -print
