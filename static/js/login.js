const loginForm = document.getElementById("loginForm");
const loginError = document.getElementById("loginError");
const loginSubmit = document.getElementById("loginSubmit");

// Submit credentials as JSON, store the returned bearer token for this browser session,
// and restore the form controls on both success and failure.
loginForm.addEventListener("submit", async (event) => {
	event.preventDefault();
	loginError.hidden = true;
	loginSubmit.disabled = true;
	loginSubmit.textContent = "Anmeldung läuft …";

	const formData = new FormData(loginForm);

	try {
		const response = await fetch(window.appUrl("/api/accounts/token"), {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({
				username: formData.get("username"),
				password: formData.get("password"),
			}),
		});

		if (!response.ok) {
			loginError.textContent = response.status === 401
				? "Benutzername oder Passwort ist falsch."
				: "Die Anmeldung ist fehlgeschlagen. Bitte versuche es erneut.";
			loginError.hidden = false;
			return;
		}

		const token = await response.json();
		sessionStorage.setItem("access_token", token.access_token);
		sessionStorage.setItem("token_type", token.token_type);
		window.location.assign(window.appUrl("/"));
	} catch {
		loginError.textContent = "Der Server ist nicht erreichbar. Bitte versuche es erneut.";
		loginError.hidden = false;
	} finally {
		loginSubmit.disabled = false;
		loginSubmit.textContent = "Anmelden";
	}
});