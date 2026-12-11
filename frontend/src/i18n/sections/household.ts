// Create/join-household screen strings.
export const householdEn = {
  // Choose-mode hero + actions
  setupTitle: "Set up your household",
  setupSubtitle: "Cook, plan, and shop together.",
  createOption: "Create a new household",
  joinOption: "Join with an invite link",

  // Create form
  createTitle: "Create a household",
  nameLabel: "Household name",
  namePlaceholder: "The Johansson kitchen",
  createSubmit: "Create household",
  creating: "Creating...",

  // Join form
  joinTitle: "Join a household",
  tokenLabel: "Invite token",
  tokenPlaceholder: "From the invite link",
  joinSubmit: "Join household",
  joining: "Joining...",

  // In-app management (Household card on the Household tab)
  manageTitle: "Household",
  memberCount_one: "{{count}} member",
  memberCount_other: "{{count}} members",
  inviteIntro: "Invite your partner or family — they'll share your recipes, plans, and shopping list.",
  inviteButton: "Invite someone",
  inviting: "Creating link...",
  inviteHint: "Send this link. They open it and sign in — even with an account they already have — and confirm. It's single-use — generate a new one if needed.",
  copyLink: "Copy link",
  copied: "Copied",
  leaveButton: "Leave household",
  leaving: "Leaving...",
  leaveConfirm: "Leave this household? You'll lose access to its recipes, plans, and shopping list unless you're invited back.",

  // Invite opened by someone who already has a household
  switchTitle: "Join {{name}}?",
  switchLeave: "You'll leave “{{current}}”. Your food log, weight and goal stay with you.",
  switchRecipes_one: "Your {{count}} saved recipe comes along.",
  switchRecipes_other: "Your {{count}} saved recipes come along.",
  switchCredits: "You'll use {{name}}'s AI credits from now on.",
  switchConfirm: "Join {{name}}",
  switchNotNow: "Not now",
  switchAlreadyMember: "You're already in {{name}}.",
  switchContinue: "Continue",
  switchLoading: "Checking the invite...",
};

export const householdSv: typeof householdEn = {
  // Choose-mode hero + actions
  setupTitle: "Skapa ditt hushåll",
  setupSubtitle: "Laga, planera och handla tillsammans.",
  createOption: "Skapa ett nytt hushåll",
  joinOption: "Gå med via en inbjudningslänk",

  // Create form
  createTitle: "Skapa ett hushåll",
  nameLabel: "Hushållsnamn",
  namePlaceholder: "Familjen Johanssons kök",
  createSubmit: "Skapa hushåll",
  creating: "Skapar...",

  // Join form
  joinTitle: "Gå med i ett hushåll",
  tokenLabel: "Inbjudningskod",
  tokenPlaceholder: "Från inbjudningslänken",
  joinSubmit: "Gå med i hushåll",
  joining: "Går med...",

  // In-app management (Household card on the Household tab)
  manageTitle: "Hushåll",
  memberCount_one: "{{count}} medlem",
  memberCount_other: "{{count}} medlemmar",
  inviteIntro: "Bjud in din partner eller familj — de delar dina recept, planer och inköpslista.",
  inviteButton: "Bjud in någon",
  inviting: "Skapar länk...",
  inviteHint: "Skicka den här länken. De öppnar den, loggar in — även med ett konto de redan har — och bekräftar. Den är engångs — skapa en ny vid behov.",
  copyLink: "Kopiera länk",
  copied: "Kopierad",
  leaveButton: "Lämna hushåll",
  leaving: "Lämnar...",
  leaveConfirm: "Lämna det här hushållet? Du förlorar åtkomst till dess recept, planer och inköpslista om du inte bjuds in igen.",

  // Invite opened by someone who already has a household
  switchTitle: "Gå med i {{name}}?",
  switchLeave: "Du lämnar ”{{current}}”. Din matlogg, vikt och ditt mål följer med dig.",
  switchRecipes_one: "Ditt {{count}} sparade recept följer med.",
  switchRecipes_other: "Dina {{count}} sparade recept följer med.",
  switchCredits: "Du använder {{name}}s AI-krediter från och med nu.",
  switchConfirm: "Gå med i {{name}}",
  switchNotNow: "Inte nu",
  switchAlreadyMember: "Du är redan med i {{name}}.",
  switchContinue: "Fortsätt",
  switchLoading: "Kollar inbjudan...",
};
