FROM golang:1.26-alpine3.23 AS build
WORKDIR /src

COPY go.mod main.go ./
RUN CGO_ENABLED=0 go build -trimpath -o /out/fgamount .

FROM alpine:3.23
COPY --from=build /out/fgamount /usr/local/bin/fgamount
USER 65532:65532
EXPOSE 8071
CMD ["/usr/local/bin/fgamount"]
