#!/usr/bin/env bash
set -euo pipefail

SOLR_VERSION="9.10.1"
INSTALL_DIR="${HOME}/opt"
SOLR_HOME="${INSTALL_DIR}/solr-${SOLR_VERSION}"

if [ -d "${SOLR_HOME}" ]; then
  echo "Solr ${SOLR_VERSION} already installed at ${SOLR_HOME}"
  exit 0
fi

mkdir -p "${INSTALL_DIR}"
cd "${INSTALL_DIR}"

URL="https://archive.apache.org/dist/solr/solr/${SOLR_VERSION}/solr-${SOLR_VERSION}.tgz"
echo "Downloading ${URL}"
curl -fSL -o "solr-${SOLR_VERSION}.tgz" "${URL}"
tar xzf "solr-${SOLR_VERSION}.tgz"
rm "solr-${SOLR_VERSION}.tgz"

echo "Installed Solr ${SOLR_VERSION} at ${SOLR_HOME}"
"${SOLR_HOME}/bin/solr" version
