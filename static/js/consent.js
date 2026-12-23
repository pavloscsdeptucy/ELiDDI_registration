/* Consent page: progress indicator + registration submit */
// Update progress indicator as participants scroll through the page
const step1 = document.getElementById("step1");
const step2 = document.getElementById("step2");
const step3 = document.getElementById("step3");
const progressFill = document.getElementById("progressFill");
 const sections = [
    document.getElementById("studyInformation"),
    document.getElementById("consentSection"),
    document.getElementById("registrationSection")
];
 function updateProgress() {
    const scrollPosition = window.scrollY + window.innerHeight * 0.35;
     let currentStep = 0;
     sections.forEach((section, index) => {
        if (scrollPosition >= section.offsetTop) {
            currentStep = index;
        }
    });
     const steps = [step1, step2, step3];
     steps.forEach((step, index) => {
        step.classList.remove("active", "completed");
         if (index < currentStep) {
            step.classList.add("completed");
        } else if (index === currentStep) {
            step.classList.add("active");
        }
    });
     progressFill.style.width = (currentStep * 50) + "%";
}
 window.addEventListener("scroll", updateProgress);
window.addEventListener("load", updateProgress);
window.addEventListener("resize", updateProgress);


// Registration submit
document.getElementById("registrationForm").addEventListener("submit", async function (event) {
  event.preventDefault();

  const consentForm = document.getElementById("consentForm");
  const message = document.getElementById("formMessage");

  if (!consentForm.reportValidity()) {
    document.getElementById("consentSection").scrollIntoView({ behavior: "smooth" });
    return;
  }
  if (!this.reportValidity()) return;

  const button = this.querySelector("button[type=submit]");
  button.disabled = true;

  const payload = {
    firstName: this.firstName.value.trim(),
    surname: this.surname.value.trim(),
    email: this.email.value.trim(),
    language: document.documentElement.lang || "en",
    consents: [1, 2, 3, 4, 5].map(n => document.getElementById("consent" + n).checked)
  };

  try {
    const res = await postJSON("/api/register", payload);
    if (res.ok) {
      document.querySelectorAll("#consentForm input, #registrationForm input, #registrationForm button")
        .forEach(el => el.disabled = true);
      showMessage(message, "success",
        "Thank you! We have sent an email to " + payload.email +
        " with your login code and the link to the study. If it does not arrive within a few minutes, " +
        "please check your spam folder. If you were already registered, no new email is sent. ");
      const link = document.createElement("a");
      link.href = "/account";
      link.textContent = "Manage your details or request a new login code";
      message.append(link, ".");
    } else {
      button.disabled = false;
      showMessage(message, "danger", errorText(res));
    }
  } catch (err) {
    button.disabled = false;
    showMessage(message, "danger", "We could not reach the server. Please check your connection and try again.");
  }
});
