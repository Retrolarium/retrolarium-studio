// The compact SDK provides the double implementation. Every finite float
// promotes exactly, and rounding to an integer needs no extra precision.
#include <math.h>
#include <windows.h>

float nearbyintf(float value) { return (float)nearbyint((double)value); }

// MinGW-w64 5 uses this query when synchronizing x87 and MXCSR rounding.
int __mingw_has_sse(void) { return IsProcessorFeaturePresent(PF_XMMI_INSTRUCTIONS_AVAILABLE) != FALSE; }
