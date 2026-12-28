// Request a reCAPTCHA v3 token when submitting, because tokens expire after 2 minutes
(() => {
    const form = document.querySelector("form[data-recaptcha-key]");
    const button = form.querySelector("button[type=submit]");

    form.addEventListener("submit", (event) => {
        if (typeof grecaptcha === "undefined") {
            // Blocked or failed to load: the server responds with an explanation
            return;
        }
        event.preventDefault();
        button.disabled = true;

        grecaptcha.ready(async () => {
            try {
                form.elements.recaptcha.value = await grecaptcha.execute(
                    form.dataset.recaptchaKey, { action: form.dataset.recaptchaAction }
                );
            } catch (error) {
                console.error("reCAPTCHA failed", error);
            }
            form.submit();
        });
    });

    // Make the button usable again after navigating back
    window.addEventListener("pageshow", () => { button.disabled = false; });
})();
