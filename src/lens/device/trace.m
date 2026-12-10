// lens-trace.dylib: injected into an app on the simulator (DYLD_INSERT_LIBRARIES, passed by simctl as
// SIMCTL_CHILD_DYLD_INSERT_LIBRARIES). Logs every user-defaults key read, the argument list being read, and
// getenv names, with whether the caller is the app's own code and the calling function, one line per first read:
//     <kind>\t<key>\t<own|framework>\t<caller symbol>
// to $TMPDIR/lens-trace.tsv in the app's container. Launch arguments (`-key value`) land in user defaults, so this
// sees every one the app reads on the screens it visits, however the code is written (or with no source at all).
#import <Foundation/Foundation.h>
#import <objc/runtime.h>
#import <dlfcn.h>
#import <mach-o/dyld.h>
#import <string.h>
#import <stdlib.h>

static FILE *gOut;
static NSMutableSet *gSeen;
static char gAppDir[1024];
static NSLock *gLock;

static void lens_log(const char *kind, NSString *key, void *ret) {
    if (!gOut || !key) return;
    Dl_info info = {0};
    const char *where = "framework", *sym = "?";
    if (dladdr(ret, &info)) {
        if (info.dli_fname && gAppDir[0] && strncmp(info.dli_fname, gAppDir, strlen(gAppDir)) == 0) where = "own";
        if (info.dli_sname) sym = info.dli_sname;
    }
    NSString *line = [NSString stringWithFormat:@"%s\t%@\t%s\t%s", kind, key, where, sym];
    [gLock lock];
    if (![gSeen containsObject:line]) {
        [gSeen addObject:line];
        fprintf(gOut, "%s\n", line.UTF8String);
        fflush(gOut);
    }
    [gLock unlock];
}

#define HOOK(SEL_NAME, KIND, RET)                                                                   \
    static RET (*orig_##KIND)(id, SEL, NSString *);                                                 \
    static RET hook_##KIND(id self, SEL _cmd, NSString *key) {                                     \
        lens_log(#KIND, key, __builtin_return_address(0));                                         \
        return orig_##KIND(self, _cmd, key);                                                       \
    }

HOOK(objectForKey:, object, id)
HOOK(stringForKey:, string, NSString *)
HOOK(boolForKey:, bool, BOOL)
HOOK(integerForKey:, integer, NSInteger)
HOOK(doubleForKey:, double, double)
HOOK(floatForKey:, float, float)
HOOK(arrayForKey:, array, NSArray *)
HOOK(dictionaryForKey:, dictionary, NSDictionary *)
HOOK(URLForKey:, url, NSURL *)
HOOK(dataForKey:, data, NSData *)
HOOK(stringArrayForKey:, stringArray, NSArray *)

static NSArray *(*orig_arguments)(id, SEL);
static NSArray *hook_arguments(id self, SEL _cmd) {
    lens_log("arguments", @"(argument list)", __builtin_return_address(0));
    return orig_arguments(self, _cmd);
}

// getenv by interposing (C, not a method)
// getenv runs while libSystem is still starting (malloc reads its settings) before Objective-C exists: log nothing
// until the constructor below has run, and never re-enter from inside a log.
static volatile int gReady;
static volatile int gInLog;   // not thread-local: TLS isn't set up that early either
char *lens_getenv(const char *name) {
    if (gReady && !gInLog && name) {
        gInLog = 1;
        @autoreleasepool { lens_log("env", [NSString stringWithUTF8String:name], __builtin_return_address(0)); }
        gInLog = 0;
    }
    return getenv(name);
}
__attribute__((used)) static struct { const void *replacement; const void *original; } lens_interpose[]
    __attribute__((section("__DATA,__interpose"))) = {{(const void *)lens_getenv, (const void *)getenv}};

static void swap(Class c, SEL sel, IMP imp, IMP *orig) {
    Method m = class_getInstanceMethod(c, sel);
    if (m) *orig = method_setImplementation(m, imp);
}

__attribute__((constructor)) static void lens_trace_start(void) {
    @autoreleasepool {
        NSString *bundle = NSBundle.mainBundle.bundlePath;
        if (bundle) strlcpy(gAppDir, bundle.fileSystemRepresentation, sizeof gAppDir);
        NSString *path = [NSTemporaryDirectory() stringByAppendingPathComponent:@"lens-trace.tsv"];
        gOut = fopen(path.fileSystemRepresentation, "a");
        gSeen = [NSMutableSet new];
        gLock = [NSLock new];
        Class d = NSUserDefaults.class;
        swap(d, @selector(objectForKey:), (IMP)hook_object, (IMP *)&orig_object);
        swap(d, @selector(stringForKey:), (IMP)hook_string, (IMP *)&orig_string);
        swap(d, @selector(boolForKey:), (IMP)hook_bool, (IMP *)&orig_bool);
        swap(d, @selector(integerForKey:), (IMP)hook_integer, (IMP *)&orig_integer);
        swap(d, @selector(doubleForKey:), (IMP)hook_double, (IMP *)&orig_double);
        swap(d, @selector(floatForKey:), (IMP)hook_float, (IMP *)&orig_float);
        swap(d, @selector(arrayForKey:), (IMP)hook_array, (IMP *)&orig_array);
        swap(d, @selector(dictionaryForKey:), (IMP)hook_dictionary, (IMP *)&orig_dictionary);
        swap(d, @selector(URLForKey:), (IMP)hook_url, (IMP *)&orig_url);
        swap(d, @selector(dataForKey:), (IMP)hook_data, (IMP *)&orig_data);
        swap(d, @selector(stringArrayForKey:), (IMP)hook_stringArray, (IMP *)&orig_stringArray);
        swap(NSProcessInfo.class, @selector(arguments), (IMP)hook_arguments, (IMP *)&orig_arguments);
        gReady = 1;
    }
}
