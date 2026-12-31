const menuButton = document.querySelector(".menu-toggle");
const navigation = document.querySelector("#site-nav");

if (menuButton && navigation) {
  menuButton.addEventListener("click", () => {
    const open = navigation.classList.toggle("open");
    menuButton.setAttribute("aria-expanded", String(open));
  });
  navigation.addEventListener("click", event => {
    if (event.target.closest("a")) {
      navigation.classList.remove("open");
      menuButton.setAttribute("aria-expanded", "false");
    }
  });
}

for (const link of document.querySelectorAll(".site-nav a")) {
  if (link.getAttribute("href") === window.location.pathname) {
    link.classList.add("active");
    link.setAttribute("aria-current", "page");
  }
}
