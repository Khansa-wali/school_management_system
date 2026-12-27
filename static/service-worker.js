
const CACHE_NAME = "schooldesk-v1";

const APP_FILES = [
    "/static/manifest.webmanifest",
    "/static/icons/schooldesk-192.png",
    "/static/icons/schooldesk-512.png"
];

// Install Service Worker
self.addEventListener("install", function (event) {
    event.waitUntil(
        caches.open(CACHE_NAME).then(function (cache) {
            return cache.addAll(APP_FILES);
        })
    );

    self.skipWaiting();
});

// Activate Service Worker
self.addEventListener("activate", function (event) {
    event.waitUntil(
        caches.keys().then(function (cacheNames) {
            return Promise.all(
                cacheNames.map(function (cacheName) {
                    if (cacheName !== CACHE_NAME) {
                        return caches.delete(cacheName);
                    }
                })
            );
        })
    );

    self.clients.claim();
});

// Cache static files only
self.addEventListener("fetch", function (event) {
    const request = event.request;

    if (
        request.method !== "GET" ||
        !request.url.startsWith(self.location.origin + "/static/")
    ) {
        return;
    }

    event.respondWith(
        caches.match(request).then(function (cachedResponse) {
            return cachedResponse || fetch(request).then(function (response) {
                if (response && response.ok) {
                    const responseCopy = response.clone();

                    caches.open(CACHE_NAME).then(function (cache) {
                        cache.put(request, responseCopy);
                    });
                }

                return response;
            });
        })
    );
});
