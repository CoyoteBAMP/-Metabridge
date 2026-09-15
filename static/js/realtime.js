(function () {
    if (window.__metabridgeSSE) return;

    function previewText(data) {
        if (data.type === "text") return (data.content && data.content.text) || "";
        return "[" + data.type + "]";
    }

    function showToast(text) {
        const el = document.createElement("div");
        el.className = "fixed top-4 right-4 z-50 bg-gray-900 text-white text-sm px-4 py-3 rounded-lg shadow-lg max-w-xs";
        el.textContent = text;
        document.body.appendChild(el);
        setTimeout(() => el.remove(), 4000);
    }

    const es = new EventSource("/events/stream");
    window.__metabridgeSSE = es;

    es.addEventListener("message", (e) => {
        const data = JSON.parse(e.data);
        if (typeof window.onMetabridgeMessage === "function") {
            window.onMetabridgeMessage(data);
        }
        if (data.direction === "inbound") {
            showToast((data.contact_name || data.contact_id || "Nuevo mensaje") + ": " + previewText(data));
        }
    });

    es.addEventListener("status", (e) => {
        const data = JSON.parse(e.data);
        if (typeof window.onMetabridgeStatus === "function") {
            window.onMetabridgeStatus(data);
        }
    });
})();
