// GPL-3.0-only. JSON dependency: nlohmann/json, MIT (supply via include path).
#include <nlohmann/json.hpp>
#include <atomic>
#include <chrono>
#include <cstdlib>
#include <cstdint>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_set>
#include <vector>
#include <future>
#include <algorithm>
#include <condition_variable>
#include <unordered_map>
#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <sys/socket.h>
#include <arpa/inet.h>
#include <unistd.h>
using SOCKET = int;
#define INVALID_SOCKET (-1)
#endif
using json = nlohmann::json;
constexpr size_t MAX_FRAME = 32 * 1024 * 1024;
static bool transfer(SOCKET socket, char* data, size_t size, bool write) {
    while (size) {
        int count = write ? send(socket, data, static_cast<int>(size), 0) : recv(socket, data, static_cast<int>(size), 0);
        if (count <= 0) return false;
        data += count; size -= count;
    }
    return true;
}
static bool receive_json(SOCKET socket, json& value) {
    uint32_t size;
    if (!transfer(socket, reinterpret_cast<char*>(&size), 4, false)) return false;
    size = ntohl(size);
    if (size > MAX_FRAME) return false;
    std::string body(size, '\0');
    if (!transfer(socket, body.data(), size, false)) return false;
    value = json::parse(body, nullptr, false);
    return !value.is_discarded();
}
static bool send_json(SOCKET socket, const json& value) {
    auto body = value.dump();
    if (body.size() > MAX_FRAME) return false;
    uint32_t size = htonl(static_cast<uint32_t>(body.size()));
    return transfer(socket, reinterpret_cast<char*>(&size), 4, true) && transfer(socket, body.data(), body.size(), true);
}
int main() {
#ifdef _WIN32
    WSADATA data; if (WSAStartup(MAKEWORD(2,2), &data)) return 1;
#endif
    auto port = std::getenv("RENPYLENS_PLUGIN_PORT"), token = std::getenv("RENPYLENS_PLUGIN_TOKEN");
    if (!port || !token) return 2;
    SOCKET socket = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    sockaddr_in address{}; address.sin_family = AF_INET; address.sin_port = htons(static_cast<uint16_t>(std::stoi(port)));
    inet_pton(AF_INET, "127.0.0.1", &address.sin_addr);
    if (socket == INVALID_SOCKET || connect(socket, reinterpret_cast<sockaddr*>(&address), sizeof(address))) return 3;
    if (!send_json(socket, {{"token",token},{"protocol",1}})) return 4;
    std::mutex output, cancel_lock, response_lock, received_lock;
    std::condition_variable response_ready;
    std::unordered_map<uint64_t,json> responses;
    std::atomic<uint64_t> sequence{1};
    std::string received;
    std::unordered_set<uint64_t> cancelled;
    std::vector<std::future<void>> jobs;
    json message;
    while (receive_json(socket,message)) {
        if (message.value("kind","") == "cancel") {
            if (message.contains("id") && message["id"].is_number_unsigned()) {
                std::lock_guard<std::mutex> lock(cancel_lock); cancelled.insert(message["id"].get<uint64_t>());
            }
            continue;
        }
        if (message.value("kind","") == "response") {
            { std::lock_guard<std::mutex> lock(response_lock); responses[message["id"].get<uint64_t>()]=message; }
            response_ready.notify_all(); continue;
        }
        if (message.value("kind","") != "request") continue;
        jobs.erase(std::remove_if(jobs.begin(),jobs.end(),[](auto& job){return job.wait_for(std::chrono::seconds(0))==std::future_status::ready;}),jobs.end());
        if (jobs.size() >= 64) {
            std::lock_guard<std::mutex> lock(output);
            send_json(socket,{{"kind","response"},{"id",message["id"]},{"error",{{"code","BUSY"},{"message","Request queue is full"},{"details",nullptr}}}});
            continue;
        }
        jobs.emplace_back(std::async(std::launch::async,[&,request=message]() {
            auto id = request["id"].get<uint64_t>();
            const auto& params = request["params"];
            auto operation = request.value("method","");
            auto method = params.value("method","");
            json reply = {{"kind","response"},{"id",id}};
            auto host_call = [&](const std::string& name,json values) {
                auto call_id=sequence.fetch_add(1);
                values["invocation"]=params["context"].value("invocation",json());
                { std::lock_guard<std::mutex> lock(output);
                  if (!send_json(socket,{{"kind","request"},{"id",call_id},{"method",name},{"params",values}}))
                      throw std::runtime_error("Host connection closed"); }
                std::unique_lock<std::mutex> lock(response_lock);
                if (!response_ready.wait_for(lock,std::chrono::seconds(15),[&]{return responses.count(call_id)>0;}))
                    throw std::runtime_error("Host callback timed out");
                auto response=responses.at(call_id);responses.erase(call_id);return response;
            };
            auto callback = [&](const std::string& name,json values) {
                auto response=host_call(name,values);
                if (response.contains("error")) reply["error"]=response["error"];
                else reply["result"]=response["result"];
            };
            try {
            if (operation == "service" && method == "wait") {
                for (int n=0;n<200;n++) {
                    { std::lock_guard<std::mutex> lock(cancel_lock); if (cancelled.count(id)) break; }
                    std::this_thread::sleep_for(std::chrono::milliseconds(10));
                }
            }
            bool stopped;
            { std::lock_guard<std::mutex> lock(cancel_lock); stopped=cancelled.erase(id)>0; }
            if (stopped) reply["error"]={{"code","CANCELLED"},{"message","Plugin task cancelled"},{"details",nullptr}};
            else if (operation=="activate") {
                auto response=host_call("events.subscribe",{{"event","example.host.changed"}});
                if(response.contains("error"))reply["error"]=response["error"];
                else reply["result"]={{"ready",true},{"services",{{"example.conformance",{"callback","echo","emit","fail","received","wait"}}}}};
            }
            else if (operation=="deactivate") reply["result"]={{"stopped",true}};
            else if (operation=="event") { std::lock_guard<std::mutex> lock(received_lock);received=params["payload"].value("text","");reply["result"]=nullptr; }
            else if (operation=="service" && (method=="echo" || method=="wait")) reply["result"]=params["params"]["text"];
            else if (operation=="service" && method=="received") { std::lock_guard<std::mutex> lock(received_lock);reply["result"]=received; }
            else if (operation=="service" && method=="callback") callback("services.call",{{"service","example.host"},{"method","echo"},{"params",params["params"]}});
            else if (operation=="service" && method=="emit") callback("events.emit",{{"event","example.conformance.changed"},{"payload",params["params"]}});
            else if (operation=="translate") {
                reply["result"]=json::array();
                for (const auto& entry:params["entries"]) reply["result"].push_back({{"id",entry["id"]},{"translation","localized "+entry["source"].get<std::string>()}});
            } else reply["error"]={{"code",method=="fail"?"EXAMPLE_ERROR":"UNKNOWN_METHOD"},{"message","Example failure"},{"details",nullptr}};
            } catch(const std::exception& error) { reply["error"]={{"code","IPC_ERROR"},{"message",error.what()},{"details",nullptr}}; }
            std::lock_guard<std::mutex> lock(output); send_json(socket,reply);
        }));
    }
    for (auto& job:jobs) job.get();
    return 0;
}
