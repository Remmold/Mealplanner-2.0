// Sign-in screen strings.
export const signinEn = {
  // Email form
  emailLabel: "Email",
  emailPlaceholder: "you@example.com",
  sendMagicLink: "Email me a sign-in link",
  sending: "Sending…",

  // Sent confirmation: tap the link, or type the code (home-screen app)
  checkInbox: "Check your inbox",
  magicLinkSent: "We sent a sign-in link and a code to <1>{{email}}</1>. Tap the link, or type the code here.",
  codeLabel: "Code from the email",
  signInWithCode: "Sign in with code",
  verifying: "Signing in…",
  codeInvalid: "That code didn't work. Check it, or send a new email.",
  useOtherEmail: "Send a new email",

  // Legal footer — named tags map to the components prop (index-proof).
  legalFooter:
    "By signing in you accept our <terms>Terms</terms> and <privacy>Privacy Policy</privacy>.",
};

export const signinSv: typeof signinEn = {
  emailLabel: "E-post",
  emailPlaceholder: "du@exempel.se",
  sendMagicLink: "Mejla mig en inloggningslänk",
  sending: "Skickar…",

  checkInbox: "Kolla din inkorg",
  magicLinkSent: "Vi skickade en inloggningslänk och en kod till <1>{{email}}</1>. Tryck på länken, eller skriv koden här.",
  codeLabel: "Kod från mejlet",
  signInWithCode: "Logga in med kod",
  verifying: "Loggar in…",
  codeInvalid: "Koden fungerade inte. Kontrollera den, eller skicka ett nytt mejl.",
  useOtherEmail: "Skicka ett nytt mejl",

  legalFooter:
    "Genom att logga in godkänner du våra <terms>villkor</terms> och vår <privacy>integritetspolicy</privacy>.",
};
