(() => {
  const form = document.querySelector("[data-appointment-booking]");
  if (!form) return;

  const doctor = form.querySelector('[name="doctor"]');
  const date = form.querySelector('[name="appointment_date"]');
  const time = form.querySelector('[name="start_time"]');
  const status = document.getElementById("slot-status");
  const feeLabel = document.getElementById("consultation-fee");
  const feeData = document.getElementById("doctor-fees");
  const fees = feeData ? JSON.parse(feeData.textContent) : {};
  let latestRequest = 0;

  function updateFee() {
    if (!feeLabel) return;
    const fee = fees[doctor.value];
    feeLabel.textContent = fee
      ? `Consultation Fee: ₹${Number(fee).toLocaleString("en-IN")}`
      : "Consultation Fee: Select a doctor to view the fee";
  }

  async function loadSlots() {
    const requestId = ++latestRequest;
    time.replaceChildren(new Option("Loading available times…", ""));
    time.disabled = true;
    if (!doctor.value || !date.value) {
      time.replaceChildren(new Option("Choose a date and doctor first", ""));
      status.textContent = "Choose a doctor and date to load available slots.";
      return;
    }

    const query = new URLSearchParams({
      doctor: doctor.value,
      date: date.value,
    });
    try {
      const response = await fetch(`${form.dataset.slotsUrl}?${query}`, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      let result;
      try {
        result = await response.json();
      } catch {
        throw new Error("Unable to read available slots. Please try again.");
      }
      if (requestId !== latestRequest) return;
      if (!response.ok) {
        throw new Error(result.error || "Unable to load available slots.");
      }
      if (!Array.isArray(result.slots)) {
        throw new Error("The availability response was invalid. Please try again.");
      }

      time.replaceChildren(new Option("Choose an available time", ""));
      for (const slot of result.slots) {
        time.add(new Option(slot.label, slot.value));
      }
      time.disabled = result.slots.length === 0;
      status.textContent = result.slots.length
        ? result.message || `${result.slots.length} available time slot(s).`
        : result.message || "No appointment times are currently available.";
    } catch (error) {
      if (requestId !== latestRequest) return;
      time.replaceChildren(new Option("Slots unavailable", ""));
      status.textContent = error.message;
    }
  }

  doctor.addEventListener("change", loadSlots);
  doctor.addEventListener("change", updateFee);
  date.addEventListener("change", loadSlots);
  updateFee();
  if (doctor.value && date.value) loadSlots();
})();
