FROM golang:1.26-alpine3.23 AS build
WORKDIR /src
COPY go.mod main.go config.go bulkhead.go ./
RUN CGO_ENABLED=0 go build -trimpath -o /out/fgproxy .

FROM alpine:3.23
WORKDIR /app
COPY --from=build /out/fgproxy /usr/local/bin/fgproxy
COPY routes.json /app/routes.json
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/fgproxy"]
