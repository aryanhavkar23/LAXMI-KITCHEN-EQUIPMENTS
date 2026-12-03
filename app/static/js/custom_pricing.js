document.addEventListener("DOMContentLoaded", () => {
    const tbody = document.getElementById("pricing-components-body");
    const addBtn = document.getElementById("add-component-row-btn");
    if (!tbody || !addBtn) {
        return;
    }

    function bindRemove(btn) {
        btn.addEventListener("click", () => {
            btn.closest("tr")?.remove();
        });
    }

    tbody.querySelectorAll(".js-remove-comp").forEach(bindRemove);

    addBtn.addEventListener("click", () => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
            <td>
                <select name="comp_category" class="form-select form-select-sm">
                    <option value="MATERIAL">Material</option>
                    <option value="LABOUR">Labour / Fabrication</option>
                    <option value="ACCESSORY">Accessory / Component</option>
                    <option value="WELDING_FINISHING">Welding &amp; Finishing</option>
                </select>
            </td>
            <td><input type="text" name="comp_name" class="form-control form-control-sm" placeholder="Item / Work name"></td>
            <td><input type="text" name="comp_description" class="form-control form-control-sm" placeholder="Description"></td>
            <td><input type="text" name="comp_grade" class="form-control form-control-sm" placeholder="Grade"></td>
            <td><input type="text" name="comp_quantity" class="form-control form-control-sm" placeholder="Qty"></td>
            <td><input type="text" name="comp_unit" class="form-control form-control-sm" placeholder="Unit"></td>
            <td><input type="text" name="comp_unit_cost" class="form-control form-control-sm" placeholder="Unit Cost"></td>
            <td><input type="text" name="comp_total_cost" class="form-control form-control-sm" placeholder="Total Cost"></td>
            <td><input type="text" name="comp_notes" class="form-control form-control-sm" placeholder="Notes"></td>
            <td class="text-center"><button type="button" class="btn btn-sm btn-outline-danger js-remove-comp">&times;</button></td>
        `;
        tbody.appendChild(tr);
        const rm = tr.querySelector(".js-remove-comp");
        if (rm) bindRemove(rm);
    });
});
