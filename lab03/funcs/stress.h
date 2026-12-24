#pragma once

inline bool is_stress_mark(unsigned char a, unsigned char b) {
    return (a == 0xcc && (b == 0x80 || b == 0x81)) ||
           (a == 0xcd && (b == 0x80 || b == 0x81));
}
