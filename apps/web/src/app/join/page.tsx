"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

export default function JoinPage() {
  const router = useRouter();
  const [message, setMessage] = useState("");
  function continueToWorkspace() {
    const token = new URLSearchParams(location.hash.slice(1)).get("token");
    if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) {
      setMessage("Open the private link supplied by a project administrator.");
      return;
    }
    sessionStorage.setItem("shipsense.join", token);
    history.replaceState(null, "", "/join");
    router.push("/workspace");
  }
  return (
    <main className="shell" id="main-content">
      <h1>Request project access</h1>
      <button type="button" onClick={continueToWorkspace}>
        Continue to workspace
      </button>
      <p role="status">{message}</p>
    </main>
  );
}
