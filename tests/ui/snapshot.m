// Offline macOS preview for the synthetic component fixtures in this directory.
#import <AppKit/AppKit.h>
#import <WebKit/WebKit.h>

@interface Preview : NSObject <WKNavigationDelegate>
@property(nonatomic, strong) WKWebView *view;
@property(nonatomic, strong) NSString *prefix;
@property(nonatomic) int mode;
@end

@implementation Preview
- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation {
    [self capture];
}

- (void)save:(NSImage *)image {
    NSBitmapImageRep *bmp = [[NSBitmapImageRep alloc] initWithData:[image TIFFRepresentation]];
    NSData *data = [bmp representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
    NSString *filename = [NSString stringWithFormat:@"%@-%d.png", self.prefix, self.mode];
    if (![data writeToFile:filename atomically:YES]) exit(2);
    self.mode++;
    [self capture];
}

- (void)capture {
    NSArray *modes = @[@"light", @"dark", @"light"];
    if (self.mode >= modes.count) exit(0);
    NSString *script = [NSString stringWithFormat:@"check('%@')", modes[self.mode]];
    [self.view evaluateJavaScript:script completionHandler:^(id result, NSError *error) {
        if (error) { NSLog(@"Check failed: %@", error); exit(1); }
        NSLog(@"%@", result);
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 150*NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
            WKSnapshotConfiguration *config = [WKSnapshotConfiguration new];
            config.snapshotWidth = @(self.view.frame.size.width / NSScreen.mainScreen.backingScaleFactor);
            [self.view takeSnapshotWithConfiguration:config completionHandler:^(NSImage *image, NSError *error) {
                if (error || !image) { NSLog(@"Capture failed: %@", error); exit(1); }
                [self save:image];
            }];
        });
    }];
}
@end

int main(int argc, char **argv) {
    if (argc != 5 || atoi(argv[3]) < 1 || atoi(argv[4]) < 1) return 2;
    @autoreleasepool {
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
        Preview *preview = [Preview new];
        preview.prefix = @(argv[2]);
        WKWebViewConfiguration *config = [WKWebViewConfiguration new];
        config.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
        CGRect frame = NSMakeRect(0, 0, atoi(argv[3]), atoi(argv[4]));
        preview.view = [[WKWebView alloc] initWithFrame:frame configuration:config];
        preview.view.navigationDelegate = preview;
        NSString *src = [NSString stringWithContentsOfFile:@(argv[1]) encoding:NSUTF8StringEncoding error:nil];
        if (!src) return 2;
        [preview.view loadHTMLString:src baseURL:nil];
        [NSApp run];
    }
}
