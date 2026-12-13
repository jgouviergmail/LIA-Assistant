// A service worker that would answer every request itself, out of the page's routing.
self.addEventListener("fetch", (event) => event.respondWith(fetch(event.request)));
