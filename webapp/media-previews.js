(function () {
    'use strict';

    var observer = null;

    function activate(video) {
        if (!video || video.dataset.previewActivated === '1') return;
        var source = video.dataset.src || video.dataset.mediaSrc || '';
        if (!source) return;
        video.dataset.previewActivated = '1';
        video.src = source;
        try {
            video.load();
        } catch (_err) {
            // Setting src is enough on browsers that reject an explicit load().
        }
    }

    function prepare(video) {
        if (!video || video.dataset.previewReady === '1') return;
        video.dataset.previewReady = '1';
        // A linked card's poster already provides its preview.
        if (video.poster && !video.controls && video.closest('a')) {
            video.preload = 'none';
            video.classList.add('loaded');
            return;
        }
        video.preload = 'metadata';
        video.addEventListener('loadedmetadata', function () {
            try {
                if (Number.isFinite(video.duration) && video.duration > 0.4) {
                    video.currentTime = Math.min(0.4, video.duration / 3);
                }
            } catch (_err) {}
        }, { once: true });
        video.addEventListener('loadeddata', function () {
            video.classList.add('loaded');
        }, { once: true });

        if (video.src && !video.dataset.src && !video.dataset.mediaSrc) return;
        if (!('IntersectionObserver' in window)) {
            activate(video);
            return;
        }
        if (!observer) {
            observer = new IntersectionObserver(function (entries, currentObserver) {
                entries.forEach(function (entry) {
                    if (!entry.isIntersecting) return;
                    currentObserver.unobserve(entry.target);
                    activate(entry.target);
                });
            }, { rootMargin: '320px 0px', threshold: 0.01 });
        }
        observer.observe(video);
    }

    window.prepareSeoCardVideo = prepare;

    // An image error is not a signal to start unbounded network retries.
    // Show the local fallback once; opening a gallery item starts a new image
    // request on explicit user interaction, without a timer or cache-busting.
    function showImageFallback(image) {
        if (!image || image.tagName !== 'IMG' || !image.dataset.fallbackSrc) return;
        if (image.dataset.mediaFallbackApplied === '1') return;
        image.dataset.mediaFallbackApplied = '1';
        image.classList.add('loaded');
        var fallback = image.dataset.fallbackSrc;
        if (image.getAttribute('src') !== fallback) image.src = fallback;
    }

    // Error does not bubble, so capture it for both initial and dynamic images.
    document.addEventListener('error', function (event) {
        showImageFallback(event.target);
    }, true);

    function prepareExisting() {
        // Deferred scripts can miss early image errors before initialization.
        document.querySelectorAll('img[data-fallback-src]').forEach(function (image) {
            if (image.complete && image.naturalWidth === 0 && image.getAttribute('src')) {
                showImageFallback(image);
            }
        });
        document.querySelectorAll('video.seo-card-video').forEach(prepare);
        document.querySelectorAll('img[loading="lazy"]').forEach(function (image) {
            var show = function () { image.classList.add('loaded'); };
            image.addEventListener('load', show, { once: true });
            image.addEventListener('error', show, { once: true });
            if (image.complete) show();
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', prepareExisting, { once: true });
    } else {
        prepareExisting();
    }
})();
