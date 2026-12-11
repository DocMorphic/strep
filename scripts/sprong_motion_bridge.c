/* Bridge the public SprongMotion 1.1 API to the offline Python animation pipeline. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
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

static sm_motion generate_timeline(sm_model model, sm_block *blocks, int count) {
    const sm_options options = sm_default_options(model);
    sm_motion timeline = sm_generate_timeline(model, blocks, count, options);
    if (sm_is_motion_valid(timeline)) return timeline;

    /* A non-final block reserves eight extra look-ahead tokens. Near the
       model's length limit, generate that block as the end of a prefix,
       then keep every prefix token when making and decoding the full clip.
       The original user actions and the final native frame clock stay intact. */
    int block, tokens, capacity;
    if (sscanf(sm_get_error(), "block %d: %d tokens with seams, over %d", &block, &tokens, &capacity) != 3
            || block < 0 || block >= count - 1 || tokens <= capacity) return timeline;
    sm_motion prefix = sm_generate_timeline(model, blocks, block + 1, options);
    if (!sm_is_motion_valid(prefix)) return prefix;
    for (int i = 0; i <= block; ++i) {
        const int first = prefix.block_start_frames[i] / model.frames_per_token;
        blocks[i].kept_codes = prefix.codes + first * model.code_layers;
    }
    timeline = sm_generate_timeline(model, blocks, count, options);
    sm_unload_motion(prefix);
    return timeline;
}

int main(int argc, char **argv) {
    /* Each timed block carries its own text, seconds and seed. The Python API
       validates all three before invoking this local executable. */
    const int block_count = (argc - 3) / 3;
    const int timeline = argc >= 9 && (argc - 3) % 3 == 0 && block_count <= 8
                         && strcmp(argv[2], "--timeline") == 0;
    if (argc != 5 && !timeline) {
        fputs("Expected model and prompt/seconds/seed, or --timeline followed by 2 to 8 such blocks\n", stderr);
        return 2;
    }
    sm_set_thread_count(4);
    sm_model model = sm_load_model(argv[1]);
    if (!sm_is_model_valid(model)) {
        fprintf(stderr, "%s\n", sm_get_error());
        return 1;
    }
    sm_motion motion;
    if (timeline) {
        sm_block blocks[8] = {0};
        for (int i = 0; i < block_count; ++i) {
            const int start = 3 + 3 * i;
            blocks[i].prompt = argv[start];
            blocks[i].seconds = strtof(argv[start + 1], NULL);
            blocks[i].seed = (int)strtol(argv[start + 2], NULL, 10);
        }
        motion = generate_timeline(model, blocks, block_count);
    } else {
        motion = sm_generate_motion(model, argv[2], strtof(argv[3], NULL), (int)strtol(argv[4], NULL, 10));
    }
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
    if (timeline) {
        fputs(",\"block_start_frames\":[", stdout);
        for (int i = 0; i <= motion.block_count; ++i) {
            printf("%s%d", i ? "," : "", motion.block_start_frames[i]);
        }
        putchar(']');
    }
    write_floats("rest_offsets", motion.offsets, joints * 3);
    write_floats("root_positions", motion.root, (size_t)motion.frame_count * 3);
    write_floats("joint_positions", motion.joints, samples * 3);
    write_floats("local_rotations", motion.rotations, samples * 4);
    puts("}");
    sm_unload_motion(motion);
    sm_unload_model(model);
    return ferror(stdout) ? 1 : 0;
}
