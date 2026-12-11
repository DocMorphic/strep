/* Bridge the public SprongMotion 1.1 API to the offline Python animation pipeline. */
#include <stdio.h>
#include <stdlib.h>
#include "sprongmotion.h"

/* Nine significant digits round-trip a float32. Values are read with their
   declared shapes in Python; the largest supported clip is only 200 frames. */
static void write_floats(const char *key, const float *values, size_t count) {
    printf(",\"%s\":[", key);
    for (size_t i = 0; i < count; ++i) {
        printf("%s%.9g", i ? "," : "", values[i]);
    }
    putchar(']');
}

int main(int argc, char **argv) {
    if (argc != 5) {
        fputs("Expected model, prompt, seconds and seed\n", stderr);
        return 2;
    }
    sm_set_thread_count(4);
    sm_model model = sm_load_model(argv[1]);
    if (!sm_is_model_valid(model)) {
        fprintf(stderr, "%s\n", sm_get_error());
        return 1;
    }
    sm_motion motion = sm_generate_motion(model, argv[2], strtof(argv[3], NULL), (int)strtol(argv[4], NULL, 10));
    if (!sm_is_motion_valid(motion)) {
        fprintf(stderr, "%s\n", sm_get_error());
        sm_unload_model(model);
        return 1;
    }
    size_t joints = (size_t)model.joint_count;
    size_t samples = (size_t)motion.frame_count * joints;
    printf("{\"fps\":%d,\"frames\":%d,\"joint_names\":[", motion.fps, motion.frame_count);
    for (size_t j = 0; j < joints; ++j) {
        /* Names are fixed ASCII identifiers in the pinned C implementation. */
        printf("%s\"%s\"", j ? "," : "", model.joint_names[j]);
    }
    fputs("],\"parents\":[", stdout);
    for (size_t j = 0; j < joints; ++j) {
        printf("%s%d", j ? "," : "", model.joint_parents[j]);
    }
    putchar(']');
    write_floats("rest_offsets", motion.offsets, joints * 3);
    write_floats("root_positions", motion.root, (size_t)motion.frame_count * 3);
    write_floats("joint_positions", motion.joints, samples * 3);
    write_floats("local_rotations", motion.rotations, samples * 4);
    puts("}");
    sm_unload_motion(motion);
    sm_unload_model(model);
    return ferror(stdout) ? 1 : 0;
}
