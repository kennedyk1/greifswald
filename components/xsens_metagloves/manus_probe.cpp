// Finite MANUS Core Integrated-mode diagnostic used before a recording.
// It talks to the MANUS SDK directly rather than inferring hardware state from
// USB visibility.  The Landscape callback supplies dongle, entitlement and
// glove state in one coherent snapshot.

#include "ManusSDK.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include <unistd.h>

namespace {

std::mutex g_landscape_mutex;
std::optional<Landscape> g_landscape;

void on_landscape(const Landscape* const landscape) {
  if (landscape == nullptr) {
    return;
  }
  std::lock_guard<std::mutex> lock(g_landscape_mutex);
  g_landscape = *landscape;
}

std::string json_escape(const char* value) {
  std::string output;
  for (const unsigned char character : std::string(value == nullptr ? "" : value)) {
    switch (character) {
      case '\\': output += "\\\\"; break;
      case '"': output += "\\\""; break;
      case '\n': output += "\\n"; break;
      case '\r': output += "\\r"; break;
      case '\t': output += "\\t"; break;
      default:
        if (character < 0x20) {
          output += "?";
        } else {
          output += static_cast<char>(character);
        }
    }
  }
  return output;
}

const char* side_name(Side value) {
  switch (value) {
    case Side_Left: return "left";
    case Side_Right: return "right";
    case Side_Center: return "center";
    default: return "invalid";
  }
}

const char* paired_state_name(DevicePairedState value) {
  switch (value) {
    case DevicePairedState_Paired: return "paired";
    case DevicePairedState_Unpaired: return "unpaired";
    case DevicePairedState_Pairing: return "pairing";
    default: return "unknown";
  }
}

void print_landscape(const Landscape& landscape) {
  std::cout << "\"landscape_received\":true,";
  std::cout << "\"license\":{";
  std::cout << "\"integrated\":" << (landscape.settings.license.integrated ? "true" : "false") << ",";
  std::cout << "\"sdk\":" << (landscape.settings.license.sdk ? "true" : "false") << ",";
  std::cout << "\"recording\":" << (landscape.settings.license.recording ? "true" : "false") << ",";
  std::cout << "\"max_glove_pairs\":" << landscape.settings.license.maxGlovePairs;
  std::cout << "},";

  std::cout << "\"dongles\":[";
  for (uint32_t index = 0; index < landscape.gloveDevices.dongleCount; ++index) {
    if (index != 0) std::cout << ',';
    const DongleLandscapeData& dongle = landscape.gloveDevices.dongles[index];
    std::cout << "{\"id\":" << dongle.id
              << ",\"license_type\":\"" << json_escape(dongle.licenseType) << "\""
              << ",\"license_level\":" << static_cast<int>(dongle.licenseLevel)
              << ",\"license_max_glove_pairs\":" << dongle.licenseMaxNumberOfGlovePairs
              << ",\"left_glove_id\":" << dongle.leftGloveID
              << ",\"right_glove_id\":" << dongle.rightGloveID << '}';
  }
  std::cout << "],";

  std::cout << "\"gloves\":[";
  for (uint32_t index = 0; index < landscape.gloveDevices.gloveCount; ++index) {
    if (index != 0) std::cout << ',';
    const GloveLandscapeData& glove = landscape.gloveDevices.gloves[index];
    std::cout << "{\"id\":" << glove.id
              << ",\"side\":\"" << side_name(glove.side) << "\""
              << ",\"paired_state\":\"" << paired_state_name(glove.pairedState) << "\""
              << ",\"battery_percent\":" << glove.batteryPercentage
              << ",\"dongle_id\":" << glove.dongleID
              << ",\"haptics\":" << (glove.isHaptics ? "true" : "false") << '}';
  }
  std::cout << ']';
}

void print_empty_landscape() {
  std::cout << "\"landscape_received\":false,"
            << "\"license\":null,\"dongles\":[],\"gloves\":[]";
}

}  // namespace

int main(int argc, char** argv) {
  double sample_seconds = 5.0;
  uint32_t discovery_seconds = 3;
  for (int index = 1; index < argc; ++index) {
    const std::string argument(argv[index]);
    if ((argument == "--seconds" || argument == "--discovery-seconds") && index + 1 < argc) {
      const std::string value(argv[++index]);
      try {
        std::size_t parsed = 0;
        if (argument == "--seconds") {
          sample_seconds = std::stod(value, &parsed);
          if (!std::isfinite(sample_seconds) || sample_seconds < 0 || sample_seconds > 60) {
            throw std::invalid_argument("seconds");
          }
        } else {
          const int seconds = std::stoi(value, &parsed);
          if (seconds < 0 || seconds > 60) throw std::invalid_argument("discovery seconds");
          discovery_seconds = static_cast<uint32_t>(seconds);
        }
        if (parsed != value.size()) throw std::invalid_argument("seconds");
      } catch (const std::exception&) {
        std::cerr << "Invalid value for " << argument << '\n';
        return 2;
      }
      continue;
    }
    if (argument == "--json") {
      continue;
    }
    if (argument == "--help" || argument == "-h") {
      std::cout << "Usage: station-manus-probe [--seconds SECONDS] [--discovery-seconds SECONDS] [--json]\n";
      return 0;
    }
    std::cerr << "Unknown argument: " << argument << '\n';
    return 2;
  }

  // Core Integrated writes its own operational log to stdout. Keep stdout
  // reserved for exactly one JSON document so an orchestrator can parse it;
  // forward SDK logging to stderr for the duration of the SDK session.
  const int original_stdout = dup(STDOUT_FILENO);
  if (original_stdout < 0 || dup2(STDERR_FILENO, STDOUT_FILENO) < 0) {
    std::cerr << "Could not reserve stdout for the JSON report\n";
    return 2;
  }

  const SDKReturnCode initialize_result = CoreSdk_InitializeIntegrated();
  bool initialized = initialize_result == SDKReturnCode_Success;
  SDKReturnCode callback_result = SDKReturnCode_Error;
  SDKReturnCode coordinate_result = SDKReturnCode_Error;
  SDKReturnCode discovery_result = SDKReturnCode_Error;
  SDKReturnCode hosts_result = SDKReturnCode_Error;
  SDKReturnCode connect_result = SDKReturnCode_Error;
  uint32_t host_count = 0;
  bool connected = false;

  if (initialized) {
    callback_result = CoreSdk_RegisterCallbackForLandscapeStream(on_landscape);
    CoordinateSystemVUH coordinate_system = {
        AxisView_XFromViewer, AxisPolarity_PositiveZ, Side_Right, 1.0f};
    coordinate_result = CoreSdk_InitializeCoordinateSystemWithVUH(coordinate_system, true);
    if (callback_result == SDKReturnCode_Success && coordinate_result == SDKReturnCode_Success) {
      discovery_result = CoreSdk_LookForHosts(discovery_seconds, true);
      if (discovery_result == SDKReturnCode_Success) {
        hosts_result = CoreSdk_GetNumberOfAvailableHostsFound(&host_count);
        if (hosts_result == SDKReturnCode_Success && host_count > 0) {
          std::vector<ManusHost> hosts(host_count);
          const SDKReturnCode hosts_data_result = CoreSdk_GetAvailableHostsFound(hosts.data(), host_count);
          if (hosts_data_result == SDKReturnCode_Success) {
            connect_result = CoreSdk_ConnectToHost(hosts.front());
            bool connection_value = false;
            if (connect_result == SDKReturnCode_Success &&
                CoreSdk_GetIsConnectedToCore(&connection_value) == SDKReturnCode_Success) {
              connected = connection_value;
            }
            if (connected) {
              std::this_thread::sleep_for(std::chrono::duration<double>(sample_seconds));
            }
          } else {
            connect_result = hosts_data_result;
          }
        }
      }
    }
  }

  std::optional<Landscape> landscape;
  {
    std::lock_guard<std::mutex> lock(g_landscape_mutex);
    landscape = g_landscape;
  }

  if (initialized) {
    CoreSdk_ShutDown();
  }
  std::cout.flush();
  if (dup2(original_stdout, STDOUT_FILENO) < 0) {
    std::cerr << "Could not restore stdout for the JSON report\n";
    close(original_stdout);
    return 2;
  }
  close(original_stdout);

  const bool ok = connected && landscape.has_value();
  bool paired_glove = false;
  if (ok) {
    const auto& devices = landscape->gloveDevices;
    for (uint32_t index = 0; index < devices.gloveCount; ++index) {
      paired_glove = paired_glove || devices.gloves[index].pairedState == DevicePairedState_Paired;
    }
  }
  const bool ready = ok && landscape->settings.license.integrated &&
      landscape->gloveDevices.dongleCount > 0 && paired_glove;
  std::cout << '{'
            << "\"schema_version\":1,\"probe\":\"manus\","
            << "\"ok\":" << (ok ? "true" : "false") << ','
            << "\"ready\":" << (ready ? "true" : "false") << ','
            << "\"sdk\":{"
            << "\"initialize_return_code\":" << static_cast<int>(initialize_result) << ','
            << "\"landscape_callback_return_code\":" << static_cast<int>(callback_result) << ','
            << "\"coordinate_return_code\":" << static_cast<int>(coordinate_result) << ','
            << "\"discovery_return_code\":" << static_cast<int>(discovery_result) << ','
            << "\"hosts_return_code\":" << static_cast<int>(hosts_result) << ','
            << "\"connect_return_code\":" << static_cast<int>(connect_result) << ','
            << "\"discovered_core_hosts\":" << host_count << ','
            << "\"connected_to_core\":" << (connected ? "true" : "false") << "},";
  if (landscape) {
    print_landscape(*landscape);
  } else {
    print_empty_landscape();
  }
  std::cout << "}\n";
  return ok ? 0 : 2;
}
