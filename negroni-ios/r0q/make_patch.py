#!/usr/bin/env python3
"""Generate negroni-ios/xnu/patches-iosplus10/0600-negroni-r0q-galaxy-s22.patch from reconstructed sources.

Inputs: ~/ios-work/rec/<file>/a/<path> (tools/reconstruct_negroni_file.sh, i.e. the tree after 0001..0500).
Every edit must match exactly once. Writes the unified diff to argv[1].
"""
import difflib
import os
import sys

REC = os.path.expanduser('~/ios-work/rec')
HERE = os.path.dirname(os.path.abspath(__file__))


def src(path):
    return open(os.path.join(REC, os.path.basename(path), 'a', path)).read()


def sub(text, old, new, path):
    n = text.count(old)
    if n != 1:
        sys.exit('%s: %d matches for %r' % (path, n, old[:60]))
    return text.replace(old, new)


files = {}

# 1. touch: negronitouch=2 selects the Galaxy S22 STM FTS driver (negroni_touch/r0q_fts.h)
p = 'bsd/dev/negroni_touch.c'
t = src(p)
t = sub(t, 'static uint32_t touch_dark_ms = 50;\n',
        'static uint32_t touch_dark_ms = 50;\n'
        'static int touch_board = 1;     /* 0600: negronitouch value, 2 = Galaxy S22 (r0q) STM FTS2BA61Y */\n'
        '#include "negroni_touch/r0q_fts.h"\n', p)
t = sub(t, '\t(void)PE_parse_boot_argn("negronitouchdelay", &delay_s, sizeof(delay_s));\n',
        '\t(void)PE_parse_boot_argn("negronitouchdelay", &delay_s, sizeof(delay_s));\n'
        '\tif (touch_board == 2) {\n'
        '\t\tprintf("NEGRONI TOUCH: Galaxy S22 STM FTS over GPIO SPI, starting in %u s\\n", delay_s);\n'
        '\t\tIOSleep(delay_s * 1000u);\n'
        '\t\tr0q_touch_thread(st.log, touch_dark_ms);\n'
        '\t\tgoto out;\n'
        '\t}\n', p)
t = sub(t, '\t(void)PE_parse_boot_argn("negronitouch", &enabled, sizeof(enabled));\n',
        '\t(void)PE_parse_boot_argn("negronitouch", &enabled, sizeof(enabled));\n'
        '\ttouch_board = enabled;\n', p)
files[p] = t
files['bsd/dev/negroni_touch/r0q_fts.h'] = open(os.path.join(HERE, 'r0q_fts.h')).read()

# 2. RPMh: the S22 touch rails
p = 'bsd/dev/negroni_rpmh.c'
t = src(p)
t = sub(t, '/*\n * 0372: APPS (DRV 2) ACTIVE votes for the USB PHY supply rails',
        '/*\n'
        ' * 0600: Galaxy S22 (r0q) touch supplies (live DT touchscreen@0): tsp_io = pm8350c_l8 1.8 V, tsp_avdd =\n'
        ' * pm8350c_l11 3.0 V, both qcom,set 3, HPM as the ldoc11 vote above. Returns a mask of failed rails.\n'
        ' */\n'
        'int negroni_rpmh_r0q_touch_rails(void);\n'
        'int\n'
        'negroni_rpmh_r0q_touch_rails(void)\n'
        '{\n'
        '\tstatic const struct { const char *res; unsigned mv; } rails[] = { { "ldoc8", 1800 }, { "ldoc11", 3000 } };\n'
        '\tint failed = 0;\n'
        '\tfor (unsigned i = 0; i < sizeof(rails) / sizeof(rails[0]); ++i) {\n'
        '\t\tint error = EBUSY;\n'
        '\t\tfor (unsigned t = 0; t < 20 && error == EBUSY; ++t) {\n'
        '\t\t\terror = rh_vreg_enable(rails[i].res, rails[i].mv, 7);\n'
        '\t\t\tif (error == EBUSY) {\n'
        '\t\t\t\tdelay(2000);\n'
        '\t\t\t}\n'
        '\t\t}\n'
        '\t\tprintf("NEGRONI RPMH: 0600 r0q touch rail %s %u mV HPM on: %s (errno %d)\\n", rails[i].res, rails[i].mv,\n'
        '\t\t    error ? "FAILED" : "voted", error);\n'
        '\t\tif (error) {\n'
        '\t\t\tfailed |= 1 << i;\n'
        '\t\t}\n'
        '\t}\n'
        '\treturn failed;\n'
        '}\n'
        '\n'
        '/*\n * 0372: APPS (DRV 2) ACTIVE votes for the USB PHY supply rails', p)
files[p] = t

# 3. keys: negronikeys_swapvol=1 (Galaxy S22: volume up is PM8350 GPIO6, volume down is PON RESIN)
p = 'bsd/dev/negroni_keys.c'
t = src(p)
t = sub(t, 'static int keys_log;\n',
        'static int keys_log;\nstatic int keys_swapvol;   /* 0600: negronikeys_swapvol=1 swaps HID keys 1 and 2 (Galaxy S22) */\n', p)
t = sub(t, '\t\t\t\t\tnegroni_hid_key(k, now);\n',
        '\t\t\t\t\tnegroni_hid_key(keys_swapvol && k ? 3 - k : k, now);\n', p)
t = sub(t, '\t(void)PE_parse_boot_argn("negronikeyslog", &keys_log, sizeof(keys_log));\n',
        '\t(void)PE_parse_boot_argn("negronikeyslog", &keys_log, sizeof(keys_log));\n'
        '\t(void)PE_parse_boot_argn("negronikeys_swapvol", &keys_swapvol, sizeof(keys_swapvol));\n', p)
files[p] = t

# 4. IOMFB SwapEnd: iOS 16 sends the 0x46c record this driver was written for, iOS 18 0x514 (translated)
p = 'iokit/Kernel/arm/NegroniFramebuffer.cpp'
t = src(p)
t = sub(t, '\t\tconst uint8_t *in = (const uint8_t *)args->structureInput;\n'
           '\t\tif (args->structureInputDescriptor != NULL || args->structureInputSize < 0x514) {\n'
           '\t\t\tret = kIOReturnBadArgument;\n'
           '\t\t\tbreak;\n'
           '\t\t}\n'
           '\t\tbzero(rec, sizeof(rec));\n',
        '\t\tconst uint8_t *in = (const uint8_t *)args->structureInput;\n'
        '\t\tif (args->structureInputDescriptor != NULL || args->structureInputSize < NEGRONI_FB_SWAP_REC_SIZE) {\n'
        '\t\t\tret = kIOReturnBadArgument;\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tif (args->structureInputSize < 0x514) {\n'
        '\t\t\t/* 0600: iOS 16 (20H392): the legacy record as is (verified in IOMobileFramebuffer kern_SwapEnd) */\n'
        '\t\t\tmemcpy(rec, in, sizeof(rec));\n'
        '\t\t\tfFB->layersOwner(this, false);\n'
        '\t\t\tfFB->swap(rec);\n'
        '\t\t\tbreak;\n'
        '\t\t}\n'
        '\t\tbzero(rec, sizeof(rec));\n', p)
# 4b. negronifb_fit=1: the 1125x2436 display scaled onto the whole panel (Galaxy S22 1080x2340: the iPhone 12 mini way)
#     instead of its centred panel-sized part. Every frame goes through the 0398 CPU composition as a scaled layer.
t = sub(t, '\tint32_t       fOffX, fOffY;             /* logical origin of the panel */\n',
        '\tint32_t       fOffX, fOffY;             /* logical origin of the panel */\n'
        '\tbool          fFit;                     /* 0600: negronifb_fit=1, the display scaled onto the whole panel */\n', p)
t = sub(t, '\tfOffX = (int32_t)(fLogicalW - fWidth) / 2;\n\tfOffY = (int32_t)(fLogicalH - fHeight) / 2;\n',
        '\tfOffX = (int32_t)(fLogicalW - fWidth) / 2;\n\tfOffY = (int32_t)(fLogicalH - fHeight) / 2;\n'
        '\tint fit = 0;\n'
        '\tPE_parse_boot_argn("negronifb_fit", &fit, sizeof(fit));\n'
        '\tfFit = fit != 0 && (fLogicalW != fWidth || fLogicalH != fHeight);\n'
        '\tif (fFit) {\n'
        '\t\tIOLog("NEGRONI FB: 0600 fit: the %ux%u display scaled onto the whole %ux%u panel (CPU composition)\\n",\n'
        '\t\t    fLogicalW, fLogicalH, fWidth, fHeight);\n'
        '\t}\n', p)
t = sub(t, '\treturn n > 1;\n}\n',
        '\treturn n > 1 || (fFit && n == 1);    /* 0600: fit scales every frame */\n}\n', p)
t = sub(t, '\t\tl->px = dx - fOffX;     /* logical (presented) display coordinates -> panel coordinates */\n'
           '\t\tl->py = dy - fOffY;\n',
        '\t\tif (fFit) {\n'
        '\t\t\t/* 0600: display coordinates scaled onto the panel; the layer is then a scaled one (nearest) */\n'
        '\t\t\tint32_t ex = (int32_t)(((int64_t)(dx + bw) * fWidth) / fLogicalW);\n'
        '\t\t\tint32_t ey = (int32_t)(((int64_t)(dy + bh) * fHeight) / fLogicalH);\n'
        '\t\t\tdx = (int32_t)(((int64_t)dx * fWidth) / fLogicalW);\n'
        '\t\t\tdy = (int32_t)(((int64_t)dy * fHeight) / fLogicalH);\n'
        '\t\t\tbw = ex > dx ? ex - dx : 1;\n'
        '\t\t\tbh = ey > dy ? ey - dy : 1;\n'
        '\t\t\tl->px = dx;\n'
        '\t\t\tl->py = dy;\n'
        '\t\t} else {\n'
        '\t\t\tl->px = dx - fOffX;     /* logical (presented) display coordinates -> panel coordinates */\n'
        '\t\t\tl->py = dy - fOffY;\n'
        '\t\t}\n', p)
files[p] = t

# 4c. HID: with negronifb_fit=1 the touch driver reports display coordinates (no panel offset or clamp)
p = 'iokit/Kernel/arm/hid/NegroniHID.cpp'
t = src(p)
t = sub(t, '\tint fLogicalW, fLogicalH, fOffX, fOffY, fShift;\n',
        '\tint fLogicalW, fLogicalH, fOffX, fOffY, fShift, fFit;\n', p)
t = sub(t, '\tfOffY -= fShift;\n',
        '\tfOffY -= fShift;\n'
        '\t/* 0600: negronifb_fit=1: the touch driver reports display (1125x2436) coordinates */\n'
        '\tfFit = 0;\n'
        '\tPE_parse_boot_argn("negronifb_fit", &fFit, sizeof(fFit));\n', p)
t = sub(t, '\tx = x < 0 ? 0 : (x > 1079 ? 1079 : x);\n\ty = y < 0 ? 0 : (y > 2411 ? 2411 : y);\n',
        '\tif (fFit) {\n'
        '\t\tx = x < 0 ? 0 : (x > fLogicalW - 1 ? fLogicalW - 1 : x);\n'
        '\t\ty = y < 0 ? 0 : (y > fLogicalH - 1 ? fLogicalH - 1 : y);\n'
        '\t} else {\n'
        '\t\tx = x < 0 ? 0 : (x > 1079 ? 1079 : x);\n'
        '\t\ty = y < 0 ? 0 : (y > 2411 ? 2411 : y);\n'
        '\t}\n', p)
t = sub(t, '\tIOFixed nx = (IOFixed)(((int64_t)(x + fOffX) << 16) / fLogicalW);\n'
           '\tint ly = y + fOffY;\n'
           '\tif (fShift && y >= 2412 - 24) {\n',
        '\tIOFixed nx = (IOFixed)(((int64_t)(x + (fFit ? 0 : fOffX)) << 16) / fLogicalW);\n'
        '\tint ly = y + (fFit ? 0 : fOffY);\n'
        '\tif (!fFit && fShift && y >= 2412 - 24) {\n', p)
files[p] = t

# 5. IOSurface lock result: iOS 18 layout only with negroniarm64e=1 (iOS 18 userland), else the iOS 16 one
p = 'iokit/Kernel/arm/NegroniSurface.cpp'
t = src(p)
t = sub(t, '#define NEGRONI_SURFACE_RESULT_SIZE       0xc68   /* iOS 18: 0x88 header + 20 planes * 0x98 */\n',
        '/* 0600: iOS 18 (negroniarm64e=1): 0x88 header + 20 planes * 0x98; iOS 16: 0x68 + 20 * 0x80 */\n'
        'extern "C" bool negroni_arm64e_enabled(void);  /* bsd/kern/kern_exec.c */\n'
        '#define NEGRONI_SURFACE_RESULT_SIZE       (negroni_arm64e_enabled() ? 0xc68u : 0xa68u)\n', p)
t = sub(t, '\tbzero(out, NEGRONI_SURFACE_RESULT_SIZE);\n',
        '\tbzero(out, NEGRONI_SURFACE_RESULT_SIZE);\n'
        '\tif (!negroni_arm64e_enabled()) {\n'
        '\t\t/* 0600: iOS 16 (20H392) layout (IOSurfaceClient + 0x68), as before 0500 */\n'
        '\t\tput64(out, 0x00, ref->data->getAddress() + s->wrapDelta);\n'
        '\t\tput64(out, 0x08, ref->state->getAddress());\n'
        '\t\tput64(out, 0x10, ref->state->getAddress() + NEGRONI_SURFACE_TIMESTAMPS);\n'
        '\t\tput32(out, 0x18, s->id);\n'
        '\t\tput32(out, 0x1c, s->allocSize);\n'
        '\t\tput32(out, 0x20, s->width);\n'
        '\t\tput32(out, 0x24, s->height);\n'
        '\t\tput32(out, 0x28, s->bytesPerRow);\n'
        '\t\tput32(out, 0x2c, s->offset);\n'
        '\t\tput32(out, 0x30, s->pixelFormat);\n'
        '\t\tput32(out, 0x34, s->allocSize);\n'
        '\t\tput32(out, 0x38, s->planeCount);\n'
        '\t\tmemcpy(out + 0x40, &s->bytesPerElement, 2);\n'
        '\t\tout[0x42] = s->elementWidth;\n'
        '\t\tout[0x43] = s->elementHeight;\n'
        '\t\tput32(out, 0x44, s->cacheMode);\n'
        '\t\tput32(out, 0x50, s->parentID);\n'
        '\t\tput32(out, 0x54, 1);\n'
        '\t\tfor (uint32_t i = 0; i < s->planeCount && i < 20; i++) {\n'
        '\t\t\tuint8_t *p = out + 0x68 + i * 0x80;\n'
        '\t\t\tconst struct negroni_surface_plane *pl = &s->planes[i];\n'
        '\t\t\tput32(p, 0x00, pl->width);\n'
        '\t\t\tput32(p, 0x04, pl->height);\n'
        '\t\t\tput32(p, negroni_surface_plane_bpr_at, pl->bytesPerRow);\n'
        '\t\t\tput32(p, 0x0c, pl->offset);\n'
        '\t\t\tput32(p, 0x14, pl->size);\n'
        '\t\t\tmemcpy(p + 0x18, &pl->bytesPerElement, 2);\n'
        '\t\t\tp[0x1a] = pl->elementWidth;\n'
        '\t\t\tp[0x1b] = pl->elementHeight;\n'
        '\t\t}\n'
        '\t\treturn;\n'
        '\t}\n', p)
files[p] = t

out = []
for path in sorted(files):
    new = files[path].splitlines(keepends=True)
    try:
        old = src(path).splitlines(keepends=True)
        a = 'a/' + path
    except FileNotFoundError:
        old, a = [], '/dev/null'
    out.append('diff --git a/%s b/%s\n' % (path, path))
    if not old:
        out.append('new file mode 100644\n')
    out.extend(difflib.unified_diff(old, new, a, 'b/' + path, n=3))
body = ''.join(out)
header = ('From: negroni-r0q\n'
          'Subject: [PATCH] negroni: Galaxy S22 (r0q) support on the iOS 16 userland\n\n'
          '- negronitouch=2: STM FTS2BA61Y touch over bit-banged SPI (GPIO 28-31, ATTN 46), RPMh ldoc8/ldoc11 votes\n'
          '- negronikeys_swapvol=1: S22 volume key wiring\n'
          '- SwapEnd: accept the iOS 16 0x46c record (0500 required the iOS 18 0x514 one)\n'
          '- IOSurface lock result: iOS 18 layout only with negroniarm64e=1, else the iOS 16 layout\n'
          '---\n')
open(sys.argv[1], 'w', newline='\n').write(header + body)
print('wrote', sys.argv[1], len(body.splitlines()), 'lines,', len(files), 'files')
