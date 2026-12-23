#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <assert.h>
#include "fw_schedule.h"
#include "cJSON.h"

enum { W = 128, H = 64 };
static unsigned char pixels[H][W][3];
static cJSON *lines;

static void draw(void *ctx, int x, int y, FwRgb c){
    assert(0 <= x && x < W && 0 <= y && y < H);
    pixels[y][x][0] = c.r;
    pixels[y][x][1] = c.g;
    pixels[y][x][2] = c.b;
}

int __real_fw_text_draw_bg(const FwSurface*, int, int, const char*, FwRgb, FwRgb, int);
int __wrap_fw_text_draw_bg(const FwSurface *s, int x, int y, const char *text, FwRgb color, FwRgb bg, int scale) {
    cJSON *line = cJSON_CreateObject();
    cJSON_AddNumberToObject(line, "x", x);
    cJSON_AddNumberToObject(line, "y", y);
    cJSON_AddNumberToObject(line, "scale", scale);
    cJSON_AddStringToObject(line, "text", text);
    cJSON_AddItemToArray(lines, line);
    return __real_fw_text_draw_bg(s, x, y, text, color, bg, scale);
}

int main(int argc, char **argv) {
    char in[8194]={0}, why[256]={0}, out[8192], before[8192];
    uint8_t store[FW_SCHED_BLOB_MAX];
    FwSchedule parsed, sched;
    FwSchedView view;
    FwSurface surface = {NULL, W, H, draw, NULL};
    size_t n = fread(in, 1, sizeof(in)-1, stdin);
    if (n > 8192 || !fw_sched_parse(in, &parsed, why, sizeof(why))) {
        fprintf(stderr, "Invalid input: %s\n", n > 8192 ? "exceeds firmware limit" : why);
        return 2;
    }
    n = fw_sched_save(&parsed, store, sizeof(store));
    assert(n && fw_sched_load(&sched, store, n));
    assert(fw_sched_json(&parsed, before, sizeof(before)) < sizeof(before));
    assert(fw_sched_json(&sched, out, sizeof(out)) < sizeof(out));
    assert(!strcmp(before, out));
    uint32_t now = argc > 1 ? fw_sync_parse_time(argv[1]) : sched.count ? sched.legs[0].dep_at : 1;
    if (!now) {fprintf(stderr, "Pass an ISO timestamp as first argument.\n"); return 2;}
    fw_sched_view(&sched, now, &view);
    cJSON *result=cJSON_CreateObject();
    cJSON_AddItemToObject(result, "schedule", cJSON_Parse(out));
    cJSON_AddNumberToObject(result, "storage_bytes", n);
    cJSON_AddNumberToObject(result, "upcoming_count", view.upcoming_count);
    cJSON_AddBoolToObject(result, "has_active", view.has_active);
    lines = cJSON_AddArrayToObject(result,"message_screen");
    if (view.has_active) {
        char a[256], b[256];
        fw_sync_flight(&view.active,a,sizeof(a));
        cJSON_AddStringToObject(result,"active",a);
        fw_sync_message_footers(sched.message,20,a,b,sizeof(a));
        cJSON_AddStringToObject(result,"footer1",a);
        cJSON_AddStringToObject(result,"footer2",b);
        fw_screen_sync_message(&surface,NULL,&view.active,NULL,sched.message,0,now);
        if (argc > 2) {
            FILE *fp=fopen(argv[2],"wb");
            if (!fp) {perror(argv[2]); return 1;}
            fprintf(fp,"P6\n%d %d\n255\n",W,H);
            assert(fwrite(pixels,1,sizeof(pixels),fp)==sizeof(pixels));
            fclose(fp);
        }
    }
    char *text = cJSON_PrintUnformatted(result);
    puts(text); cJSON_free(text); cJSON_Delete(result);
    return 0;
}
