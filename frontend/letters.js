// GDPR request letters. Pure functions: they build plain text from a company row
// and never touch the page or the network. The user copies the text and sends it
// from their own mail program.

export const LETTER_TYPES = {
  erasure: "Deletion (Article 17)",
  access: "Access (Article 15)",
};

export const NAME_PLACEHOLDER = "[Your full name]";

// The letter type that fits a triage decision. Anything other than an access
// request defaults to deletion, the more common request.
export function letterTypeFor(status) {
  return status === "Access request" ? "access" : "erasure";
}

// "a@example.com; b@example.com" -> ["a@example.com", "b@example.com"]
function splitAddresses(value) {
  return String(value || "").split(";").map((a) => a.trim()).filter(Boolean);
}

function companyName(company) {
  return (company.sender_name || "").trim() || company.domain || "your company";
}

function addressBlock(company) {
  const addresses = splitAddresses(company.sent_to_address);
  if (addresses.length === 0) {
    return ["My email address: [your email address]"];
  }
  return [
    addresses.length === 1
      ? "You have sent email to me at this address, which you can use to find my records:"
      : "You have sent email to me at these addresses, which you can use to find my records:",
    ...addresses.map((a) => `  - ${a}`),
  ];
}

export function letterSubject(type) {
  return type === "access"
    ? "Subject access request under GDPR Article 15"
    : "Request for erasure of personal data under GDPR Article 17";
}

// today: a "YYYY-MM-DD" string, passed in so the output is predictable.
export function letterBody(type, company, today) {
  const greeting = `Dear ${companyName(company)} data protection team,`;
  const identity = addressBlock(company);
  const closing = [
    "Under Article 12(3) of the GDPR, please respond without undue delay and in any " +
      "event within one month of receiving this request.",
    "",
    "If you need more information to confirm my identity, please tell me what you need. " +
      "Please do not ask for more than is necessary to identify me.",
    "",
    "Kind regards,",
    NAME_PLACEHOLDER,
    today,
  ];

  const request = type === "access"
    ? [
        "I am making a subject access request under Article 15 of the General Data " +
          "Protection Regulation (GDPR).",
        "",
        ...identity,
        "",
        "Please send me:",
        "  - a copy of all personal data you hold about me;",
        "  - the purposes for which you process it;",
        "  - the categories of personal data concerned;",
        "  - the recipients or categories of recipients you have shared it with;",
        "  - how long you will keep it, or how that period is decided;",
        "  - where you obtained it, if not from me;",
        "  - whether you use it for automated decision-making, including profiling.",
      ]
    : [
        "I am asking you to erase all personal data you hold about me, under Article 17 " +
          "of the General Data Protection Regulation (GDPR).",
        "",
        ...identity,
        "",
        "Please also:",
        "  - confirm in writing once my data has been erased;",
        "  - tell any recipients you have shared my data with about this request (Article 19);",
        "  - stop using my data for direct marketing (Article 21(3)).",
      ];

  return [greeting, "", ...request, "", ...closing].join("\n");
}
