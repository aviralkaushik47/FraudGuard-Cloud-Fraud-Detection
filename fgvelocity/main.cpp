#include "velocity.hpp"

#include <httplib.h>
#include <nlohmann/json.hpp>

#include <charconv>
#include <cstdlib>
#include <iostream>
#include <string>
#include <system_error>

namespace {

using nlohmann::json;

void send_json(httplib::Response& response, int status, const json& body) {
    response.status = status;
    response.set_content(body.dump(), "application/json");
}

}  //namespace

int main() {
    //read the limit at startup so Docker or Rancher can set it for each run
    const char* configured_limit = std::getenv("VELOCITY_LIMIT");
    if (configured_limit == nullptr) {
        std::cerr << "Set VELOCITY_LIMIT to a non-negative integer.\n";
        return EXIT_FAILURE;
    }

    //check that the whole value is a non-negative integer
    const std::string_view limit_text(configured_limit);
    const char* const limit_end = limit_text.data() + limit_text.size();
    std::size_t limit = 0;
    const auto parsed = std::from_chars(limit_text.data(), limit_end, limit);
    if (parsed.ec != std::errc{} || parsed.ptr != limit_end) {
        std::cerr << "Set VELOCITY_LIMIT to a non-negative integer.\n";
        return EXIT_FAILURE;
    }

    httplib::Server server;
    //rancher calls this endpoint to check whether the pod is ready
    server.Get("/health", [](const httplib::Request&, httplib::Response& response) {
        send_json(response, 200, {{"status", "ok"}});
    });

    server.Post("/check", [limit](const httplib::Request& request, httplib::Response& response) {
        //check that the payload has an items string before running the rule
        const auto body = json::parse(request.body, nullptr, false);
        if (!body.is_object() || !body.contains("items") || !body.at("items").is_string()) {
            send_json(response, 400, {{"error", "items must be a comma-separated string"}});
            return;
        }

        const auto& items = body.at("items").get_ref<const std::string&>();
        //the coordinator matches each reason to a transaction by its position in this array
        json reasons = json::array();
        for (const bool flagged : check_velocity(items, limit)) {
            if (flagged) {
                reasons.push_back("card velocity");
            } else {
                reasons.push_back(nullptr);
            }
        }
        send_json(response, 200, {{"reasons", reasons}});
    });

    //bind to all container interfaces so the Kubernetes Service can reach the app
    constexpr int port = 8072;
    std::cout << "Velocity listening on port " << port << std::endl;
    if (!server.listen("0.0.0.0", port)) {
        std::cerr << "Unable to listen on port " << port << '\n';
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
