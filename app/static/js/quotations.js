document.addEventListener("DOMContentLoaded", () => {
    const formContainer = document.getElementById("quotation-form-root");
    if (!formContainer) {
        return;
    }

    const customersData = JSON.parse(formContainer.dataset.customers || "[]");
    const productsData = JSON.parse(formContainer.dataset.products || "[]");
    const customerMap = new Map(customersData.map((c) => [String(c.id), c]));
    const productMap = new Map(productsData.map((p) => [String(p.id), p]));

    const customerSelect = document.getElementById("customer_id");
    const contactPersonInput = document.getElementById("customer_contact_person_snapshot");
    const phoneInput = document.getElementById("customer_phone_snapshot");
    const emailInput = document.getElementById("customer_email_snapshot");
    const addressInput = document.getElementById("customer_address_snapshot");

    if (customerSelect) {
        customerSelect.addEventListener("change", () => {
            const cust = customerMap.get(customerSelect.value);
            if (!cust) return;
            if (contactPersonInput) contactPersonInput.value = cust.contact_person || "";
            if (phoneInput) phoneInput.value = cust.phone || "";
            if (emailInput) emailInput.value = cust.email || "";
            if (addressInput) addressInput.value = cust.address || "";
        });
    }

    const itemsBody = document.getElementById("quotation-items-body");
    const addCatalogRowBtn = document.getElementById("add-catalog-row-btn");
    const addCustomRowBtn = document.getElementById("add-custom-row-btn");

    function renumberRows() {
        if (!itemsBody) return;
        const rows = itemsBody.querySelectorAll("tr.quotation-item-row");
        rows.forEach((row, index) => {
            const srCell = row.querySelector(".js-sr-no");
            if (srCell) srCell.textContent = String(index + 1);
        });
    }

    function updateRowAmount(row) {
        const qtyInput = row.querySelector(".js-qty-input");
        const rateInput = row.querySelector(".js-rate-input");
        const amountDisplay = row.querySelector(".js-amount-display");
        if (!qtyInput || !rateInput || !amountDisplay) return;
        const qty = parseFloat(qtyInput.value);
        const rate = parseFloat(rateInput.value);
        if (!isNaN(qty) && !isNaN(rate) && qty >= 0 && rate >= 0) {
            amountDisplay.textContent = "₹" + (qty * rate).toFixed(2);
        } else {
            amountDisplay.textContent = "—";
        }
    }

    function bindRowEvents(row) {
        const productSelect = row.querySelector(".js-product-select");
        const nameInput = row.querySelector(".js-item-name");
        const descInput = row.querySelector(".js-item-desc");
        const dimInput = row.querySelector(".js-item-dim");
        const matInput = row.querySelector(".js-item-mat");
        const unitInput = row.querySelector(".js-item-unit");
        const rateInput = row.querySelector(".js-rate-input");
        const priceHint = row.querySelector(".js-price-hint");
        const isCustomInput = row.querySelector(".js-is-custom");
        const qtyInput = row.querySelector(".js-qty-input");
        const removeBtn = row.querySelector(".js-remove-row");

        if (productSelect) {
            productSelect.addEventListener("change", () => {
                const prod = productMap.get(productSelect.value);
                if (!prod) {
                    if (isCustomInput) isCustomInput.value = "1";
                    if (priceHint) priceHint.textContent = "Custom item — enter rate manually.";
                    return;
                }
                if (isCustomInput) isCustomInput.value = "0";
                if (nameInput) nameInput.value = prod.product_name || "";
                if (descInput) descInput.value = prod.description || "";
                if (dimInput) dimInput.value = prod.dimensions || "";
                if (matInput) matInput.value = prod.material || "";
                if (unitInput) unitInput.value = prod.default_unit || "Nos";

                if (priceHint) {
                    if (prod.sample_unit_price) {
                        const label = prod.is_sample_price
                            ? "Sample Price (Prototype)"
                            : "Configured Price";
                        priceHint.innerHTML =
                            `${label}: ₹${prod.sample_unit_price} ` +
                            `<button type="button" class="btn btn-link btn-sm p-0 ms-1 js-apply-hint" data-price="${prod.sample_unit_price}">Use</button>`;
                        const applyBtn = priceHint.querySelector(".js-apply-hint");
                        if (applyBtn && rateInput) {
                            applyBtn.addEventListener("click", () => {
                                rateInput.value = prod.sample_unit_price;
                                updateRowAmount(row);
                            });
                        }
                    } else {
                        priceHint.textContent = "Price Not Configured — enter rate manually.";
                    }
                }
            });
        }

        if (qtyInput) qtyInput.addEventListener("input", () => updateRowAmount(row));
        if (rateInput) rateInput.addEventListener("input", () => updateRowAmount(row));

        if (removeBtn) {
            removeBtn.addEventListener("click", () => {
                const rows = itemsBody.querySelectorAll("tr.quotation-item-row");
                if (rows.length <= 1) {
                    alert("A quotation must have at least one item row.");
                    return;
                }
                row.remove();
                renumberRows();
            });
        }

        updateRowAmount(row);
    }

    function buildProductOptionsHtml() {
        let html = '<option value="">-- Custom / Manual Item --</option>';
        productsData.forEach((p) => {
            html += `<option value="${p.id}">${p.product_name} (${p.product_code})</option>`;
        });
        return html;
    }

    function addRow(isCustom) {
        if (!itemsBody) return;
        const tr = document.createElement("tr");
        tr.className = "quotation-item-row";
        tr.innerHTML = `
            <td class="text-center js-sr-no fw-semibold"></td>
            <td>
                <select name="item_product_id" class="form-select form-select-sm js-product-select mb-1">
                    ${buildProductOptionsHtml()}
                </select>
                <input type="text" name="item_name" class="form-control form-control-sm js-item-name" placeholder="Item name *" required>
                <input type="hidden" name="item_is_custom" class="js-is-custom" value="${isCustom ? "1" : "0"}">
            </td>
            <td>
                <textarea name="item_description" class="form-control form-control-sm js-item-desc" rows="2" placeholder="Description"></textarea>
                <input type="text" name="item_material" class="form-control form-control-sm js-item-mat mt-1" placeholder="Material (optional)">
            </td>
            <td><input type="text" name="item_dimensions" class="form-control form-control-sm js-item-dim" placeholder="Size / Dimensions"></td>
            <td><input type="text" name="item_gst_rate" class="form-control form-control-sm" value="18.00"></td>
            <td>
                <input type="text" name="item_quantity" class="form-control form-control-sm js-qty-input mb-1" value="1" required>
                <input type="text" name="item_unit" class="form-control form-control-sm js-item-unit" value="Nos" placeholder="Unit">
            </td>
            <td>
                <input type="text" name="item_rate" class="form-control form-control-sm js-rate-input" placeholder="Rate *" required>
                <div class="form-text small js-price-hint">${isCustom ? "Custom item — enter rate manually." : "Select product or enter rate."}</div>
            </td>
            <td class="text-end fw-semibold js-amount-display">—</td>
            <td class="text-center">
                <button type="button" class="btn btn-sm btn-outline-danger js-remove-row" title="Remove row">&times;</button>
            </td>
        `;
        itemsBody.appendChild(tr);
        bindRowEvents(tr);
        renumberRows();
    }

    if (itemsBody) {
        itemsBody.querySelectorAll("tr.quotation-item-row").forEach((row) => bindRowEvents(row));
        renumberRows();
    }

    if (addCatalogRowBtn) addCatalogRowBtn.addEventListener("click", () => addRow(false));
    if (addCustomRowBtn) addCustomRowBtn.addEventListener("click", () => addRow(true));
});
