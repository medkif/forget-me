// Text for step 2 (how to get the Gmail export from Google Takeout) and step 3 (choose the
// file). It makes no network calls.
//
// Every string is put on the page with textContent. In a step, text between backticks is
// shown as code, which is how file names are marked. Google changes the Takeout pages
// often, so check the steps against takeout.google.com before a release.

// The only web address in the app. It opens in a new tab, so the app itself stays open.
const TAKEOUT_URL = "https://takeout.google.com/";

const TEXT = {
  title: "Get your Gmail export",
  intro: "Google can give you a copy of your mail as one file. Forget Me reads that copy on this " +
    "computer to list the companies that hold your personal data. Nothing is sent anywhere.",
  before: "A Takeout export can be several gigabytes. Check that your computer has enough free " +
    "disk space for the unzipped files.",
  steps: [
    "Open {takeout} and sign in to the Google account whose mail you want to check.",
    "Click \"Deselect all\", then tick only \"Mail\". Some versions of the page call it \"Gmail\".",
    "Open the options for Mail. Choose the \"All mail\" label and the MBOX format. Google changes " +
      "these names from time to time, so look for \"All mail\" and \"MBOX\".",
    "Click \"Next step\". Choose \"Send download link by email\", \"Export once\" and the file type " +
      ".zip. Then click \"Create export\".",
    "Wait. Google may take from a few hours to several days. You will get an email with download " +
      "links. Download every zip file.",
    "Unzip the downloads. Open the folder `Takeout`, then `Mail`. Find the file " +
      "`All mail Including Spam and Trash.mbox` (the name may differ a little). Remember where it is.",
  ],
  privacy: "Already have the .mbox file? Go on to the next step. Your file stays on this computer, " +
    "and the app reads email headers only, never the message text.",
  uploadTitle: "Choose your Gmail file",
  uploadIntro: "Use the `All mail` `.mbox` file from Google Takeout. It is read in place and is not " +
    "copied anywhere. Only the sender, date and labels of each email are read.",
  zipError: "This is a zip file. Unzip it, then choose the .mbox file inside.",
};

const $ = (id) => document.getElementById(id);

function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name === "text") node.textContent = value;
    else if (name === "class") node.className = value;
    else node.setAttribute(name, value);
  }
  node.append(...children);
  return node;
}

// {takeout} becomes a link to Google Takeout. Text between backticks becomes <code>.
// Everything else is plain text.
function inline(text) {
  const nodes = [];
  for (const piece of text.split(/(\{takeout\})/)) {
    if (piece === "{takeout}") {
      nodes.push(el("a", {
        href: TAKEOUT_URL, target: "_blank", rel: "noopener noreferrer",
        class: "takeout-link", text: "takeout.google.com",
      }));
    } else {
      piece.split("`").forEach((part, i) => nodes.push(i % 2 === 1 ? el("code", { text: part }) : part));
    }
  }
  return nodes;
}

// Messages from other parts of the page.
export function guideText(key) {
  return TEXT[key];
}

export function initGuide() {
  $("step-2-title").textContent = TEXT.title;
  $("welcome-intro").textContent = TEXT.intro;
  $("welcome-before").textContent = TEXT.before;
  $("welcome-steps").replaceChildren(...TEXT.steps.map((step) => el("li", {}, inline(step))));
  $("welcome-privacy").textContent = TEXT.privacy;
  $("step-3-title").textContent = TEXT.uploadTitle;
  $("upload-intro").replaceChildren(...inline(TEXT.uploadIntro));
}
