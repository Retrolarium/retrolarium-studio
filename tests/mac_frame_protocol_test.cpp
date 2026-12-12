// Synthetic IPC contract checks. Run on GitHub, never against a private ROM.
#include "frame_protocol.hpp"
#include <cassert>
#include <cstdint>
int main() {
    std::uint32_t pixel = 0xff123456;
    retrolarium_frame::Message good{};
    good.header.msgh_id = retrolarium_frame::message_id;
    good.header.msgh_size = sizeof(good);
    good.header.msgh_bits = MACH_MSGH_BITS_COMPLEX;
    good.body.msgh_descriptor_count = 1;
    good.pixels.type = MACH_MSG_OOL_DESCRIPTOR;
    good.pixels.address = &pixel;
    good.pixels.size = 4;
    good.protocol = retrolarium_frame::version;
    good.width = good.height = 1;
    good.stride = 4;
    assert(retrolarium_frame::valid(good));
    auto bad = good;
    bad.header.msgh_size -= 4;
    assert(!retrolarium_frame::valid(bad));
    bad = good;
    bad.protocol += 1;
    assert(!retrolarium_frame::valid(bad));
    bad = good;
    bad.width = 0;
    assert(!retrolarium_frame::valid(bad));
    bad = good;
    bad.height = retrolarium_frame::max_side + 1;
    assert(!retrolarium_frame::valid(bad));
    bad = good;
    bad.stride = 0xffffffff;
    assert(!retrolarium_frame::valid(bad));
    bad = good;
    bad.pixels.size = 8;
    assert(!retrolarium_frame::valid(bad));
    bad = good;
    bad.pixels.address = nullptr;
    assert(!retrolarium_frame::valid(bad));
    bad = good;
    bad.body.msgh_descriptor_count = 2;
    assert(!retrolarium_frame::valid(bad));
    return 0;
}
