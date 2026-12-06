package fgblocklist;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonParseException;
import com.google.gson.Strictness;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.InputStreamReader;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

public final class BlocklistService {
    private static final Gson JSON = new GsonBuilder().setStrictness(Strictness.STRICT).create();
    private static final Pattern CARD_ID = Pattern.compile("[0-9]{4}");

    public static void main(String[] args) throws IOException {
        String configuredCards = System.getenv("BLOCKLIST");
        if (configuredCards == null || configuredCards.isEmpty()) {
            throw new IllegalArgumentException("Set BLOCKLIST before starting the service");
        }

        Set<String> blockedCards = Arrays.stream(configuredCards.split(",", -1))
                .map(String::strip)
                .collect(Collectors.toUnmodifiableSet());
        int port = Integer.parseInt(System.getenv().getOrDefault("PORT", "8073"));

        HttpServer server = HttpServer.create(new InetSocketAddress(port), 0);
        server.createContext("/", exchange -> handle(exchange, blockedCards));
        server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        server.start();
        System.out.println("Blocklist service listening on port " + port);
    }

    static String blocklistReason(String card, Set<String> blockedCards) {
        return blockedCards.contains(card) ? "card on blocklist" : null;
    }

    static List<String> reasonsFor(String items, Set<String> blockedCards) {
        List<String> reasons = new ArrayList<>();
        if (items.isEmpty()) {
            return reasons;
        }

        for (String transaction : items.split(",", -1)) {
            String[] parts = transaction.split("-", -1);
            if (parts.length != 3 || !CARD_ID.matcher(parts[1]).matches()) {
                throw new IllegalArgumentException("Expected amount-card-country with a four-digit card ID");
            }

            // Keep card IDs as strings so a leading zero stays part of the ID.
            reasons.add(blocklistReason(parts[1], blockedCards));
        }
        return reasons;
    }

    private static void handle(HttpExchange exchange, Set<String> blockedCards) throws IOException {
        try (exchange) {
            String path = exchange.getRequestURI().getPath();
            String method = exchange.getRequestMethod();
            if ("GET".equals(method) && "/health".equals(path)) {
                sendJson(exchange, 200, Map.of("status", "ok"));
                return;
            }
            if (!"POST".equals(method) || !"/check".equals(path)) {
                sendJson(exchange, 404, Map.of("error", "Route not found"));
                return;
            }

            JsonElement body;
            try (InputStreamReader reader = new InputStreamReader(exchange.getRequestBody(), StandardCharsets.UTF_8)) {
                body = JSON.fromJson(reader, JsonElement.class);
            } catch (JsonParseException error) {
                sendJson(exchange, 400, Map.of("error", "Expected a JSON request body"));
                return;
            }
            if (body == null) {
                sendJson(exchange, 400, Map.of("error", "Expected a JSON request body"));
                return;
            }

            JsonElement items = body.isJsonObject() ? body.getAsJsonObject().get("items") : null;
            if (items == null || !items.isJsonPrimitive() || !items.getAsJsonPrimitive().isString()) {
                sendJson(exchange, 400, Map.of("error", "items must be a comma-separated string"));
                return;
            }

            List<String> reasons;
            try {
                reasons = reasonsFor(items.getAsString(), blockedCards);
            } catch (IllegalArgumentException error) {
                sendJson(exchange, 400, Map.of("error", error.getMessage()));
                return;
            }
            sendJson(exchange, 200, Map.of("reasons", reasons));
        }
    }

    private static void sendJson(HttpExchange exchange, int status, Map<String, ?> body) throws IOException {
        byte[] bytes = JSON.toJson(body).getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, bytes.length);
        exchange.getResponseBody().write(bytes);
    }
}
