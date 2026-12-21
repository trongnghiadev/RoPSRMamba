# rocker/r-ver dùng bản chụp CRAN cố định theo phiên bản R → gói nhị phân, tái lập được.
FROM rocker/r-ver:4.4.2

ARG QUARTO=1.6.39
RUN set -eux; apt-get update; apt-get install -y --no-install-recommends curl ca-certificates; \
    curl -fsSL -o /tmp/q.deb "https://github.com/quarto-dev/quarto-cli/releases/download/v${QUARTO}/quarto-${QUARTO}-linux-amd64.deb"; \
    apt-get install -y /tmp/q.deb; rm /tmp/q.deb; rm -rf /var/lib/apt/lists/*

RUN install2.r --error --skipinstalled arrow dplyr tidyr ggplot2 gtsummary gt knitr rmarkdown mongolite \
    rstatix lme4 irr boot broom.mixed
