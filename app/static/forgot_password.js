const forgotForm = document.getElementById("forgot-form");
const forgotDone = document.getElementById("forgot-done");
forgotForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  showFormMessage(forgotForm, ".form-error", "");
  const btn = forgotForm.querySelector("button[type=submit]");
  btn.disabled = true;
  try {
    const res = await api("/api/auth/forgot-password", { method: "POST", body: { email: new FormData(forgotForm).get("email") } });
    forgotForm.hidden = true;
    forgotDone.textContent = res.message;
    forgotDone.hidden = false;
  } catch (err) {
    showFormMessage(forgotForm, ".form-error", err.message);
    btn.disabled = false;
  }
});
