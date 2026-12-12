// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2026 Retrolarium contributors
#pragma once

#include "frame_protocol.hpp"
#include <servers/bootstrap.h>
#include <cstring>
#include <stdexcept>
#include <string>
#include <vector>

namespace retrolarium_frame {
class Publisher {
public:
    ~Publisher() { disconnect(); }

    bool publish(video_manager& video, const std::string& service) {
        if (service != service_) {
            disconnect();
            if (service.compare(0, sizeof(service_prefix) - 1, service_prefix) != 0 ||
                service.size() >= BOOTSTRAP_MAX_NAME_LEN)
                throw std::runtime_error("Invalid Retrolarium frame service name");
            name_t name{};
            std::memcpy(name, service.c_str(), service.size() + 1);
            if (bootstrap_look_up(bootstrap_port, name, &port_) != KERN_SUCCESS)
                throw std::runtime_error("Studio's macOS frame service is unavailable");
            service_ = service;
        }
        s32 width, height;
        video.compute_snapshot_size(width, height);
        if (width <= 0 || height <= 0 || width > max_side || height > max_side)
            throw std::runtime_error("MAME frame dimensions exceed the Retrolarium frame protocol");
        pixels_.resize(std::size_t(width) * height);
        video.pixels(pixels_.data());

        Message message{};
        message.header.msgh_bits = MACH_MSGH_BITS_COMPLEX | MACH_MSGH_BITS(MACH_MSG_TYPE_COPY_SEND, 0);
        message.header.msgh_size = sizeof(message);
        message.header.msgh_remote_port = port_;
        message.header.msgh_id = message_id;
        message.body.msgh_descriptor_count = 1;
        message.pixels.address = pixels_.data();
        message.pixels.size = pixels_.size() * sizeof(std::uint32_t);
        message.pixels.copy = MACH_MSG_VIRTUAL_COPY;
        message.pixels.deallocate = false;
        message.pixels.type = MACH_MSG_OOL_DESCRIPTOR;
        message.protocol = version;
        message.width = width;
        message.height = height;
        message.stride = width * sizeof(std::uint32_t);
        message.sequence = ++sequence_;
        const auto result = mach_msg(&message.header, MACH_SEND_MSG | MACH_SEND_TIMEOUT, sizeof(message), 0,
                                     MACH_PORT_NULL, 0, MACH_PORT_NULL);
        if (result == MACH_SEND_TIMED_OUT) return false;  // A busy UI drops frames, never emulation input.
        if (result != KERN_SUCCESS) throw std::runtime_error("Studio's macOS frame channel was closed");
        return true;
    }

private:
    void disconnect() {
        if (port_ != MACH_PORT_NULL) mach_port_deallocate(mach_task_self(), port_);
        port_ = MACH_PORT_NULL;
        service_.clear();
    }
    mach_port_t port_ = MACH_PORT_NULL;
    std::string service_;
    std::vector<std::uint32_t> pixels_;
    std::uint64_t sequence_ = 0;
};
}  // namespace retrolarium_frame
