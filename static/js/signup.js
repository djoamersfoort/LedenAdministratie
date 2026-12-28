// Show the price for the selected membership. The prices are calculated by the server
(() => {
    const form = document.querySelector("form");
    const prices = [...form.querySelectorAll("[data-price]")];
    const daysField = form.querySelector("#days-field");

    const update = () => {
        const isStripcard = form.elements.membership.value === "strippenkaart";
        daysField.hidden = isStripcard;
        if (isStripcard) form.elements.days.value = "1";

        const key = `${form.elements.membership.value}-${form.elements.days.value}`;
        const selected = prices.find((price) => price.dataset.price === key) ?? prices[0];
        prices.forEach((price) => { price.hidden = price !== selected; });
    };

    form.addEventListener("change", update);
    // Also runs after navigating back, when the browser has restored the choices
    window.addEventListener("pageshow", update);
    update();
})();
