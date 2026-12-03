document.addEventListener("DOMContentLoaded", () => {
    const confirmForms = document.querySelectorAll("form.js-confirm-action");
    confirmForms.forEach((form) => {
        form.addEventListener("submit", (event) => {
            const message = form.getAttribute("data-confirm-message") || "Are you sure?";
            if (!window.confirm(message)) {
                event.preventDefault();
            }
        });
    });

    const gstinInput = document.getElementById("gstin");
    if (gstinInput) {
        gstinInput.addEventListener("input", () => {
            gstinInput.value = gstinInput.value.toUpperCase();
        });
    }
});
