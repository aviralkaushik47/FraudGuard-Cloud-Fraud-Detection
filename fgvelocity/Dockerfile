#use this stage to install the compiler and build the C++ executable
FROM debian:bookworm-slim AS build
RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ pkg-config libcpp-httplib-dev nlohmann-json3-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY main.cpp velocity.cpp velocity.hpp ./
RUN g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -pthread main.cpp velocity.cpp \
    $(pkg-config --cflags --libs cpp-httplib) -o fgvelocity

#keep the executable and its runtime library in the final image
FROM debian:bookworm-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends libcpp-httplib0.11 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /build/fgvelocity /usr/local/bin/fgvelocity
#run the service as an unprivileged user
USER 10001:10001
EXPOSE 8072
ENTRYPOINT ["/usr/local/bin/fgvelocity"]
