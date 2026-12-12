// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Retrolarium contributors
#pragma once

#include <mach/mach.h>
#include <cstdint>

namespace retrolarium_frame {
constexpr std::uint32_t version = 1;
constexpr mach_msg_id_t message_id = 0x52544631;
constexpr std::uint32_t max_side = 2048;
constexpr mach_port_msgcount_t queue_limit = 3;
constexpr char service_prefix[] = "org.retrolarium.playtest.";

// Mach transfers the pixel allocation as immutable out-of-line memory. The
// receiver owns that mapping until mach_msg_destroy, independently of the
// producer's next frame. Pixels are tightly packed native-endian 0x00RRGGBB.
struct Message {
    mach_msg_header_t header;
    mach_msg_body_t body;
    mach_msg_ool_descriptor_t pixels;
    std::uint32_t protocol;
    std::uint32_t width;
    std::uint32_t height;
    std::uint32_t stride;
    std::uint64_t sequence;
};
// The Mach kernel has already validated descriptor storage on receipt.
inline bool valid(const Message& message) {
    return message.header.msgh_id == message_id && message.header.msgh_size == sizeof(message) &&
           (message.header.msgh_bits & MACH_MSGH_BITS_COMPLEX) && message.body.msgh_descriptor_count == 1 &&
           message.pixels.type == MACH_MSG_OOL_DESCRIPTOR && message.protocol == version && message.width > 0 &&
           message.width <= max_side && message.height > 0 && message.height <= max_side &&
           message.stride == message.width * sizeof(std::uint32_t) &&
           message.pixels.size == message.stride * message.height && message.pixels.address;
}
}  // namespace retrolarium_frame
