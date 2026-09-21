# EyeWatt Frontend — Person 1

This package contains Person 1's frontend work:

- Welcome page
- Registration page
- Login page
- Household setup page
- Appliance-selection page
- Shared main stylesheet
- Setup-specific stylesheet
- Shared JavaScript
- Setup JavaScript

Open `index.html` with VS Code Live Server. This is frontend-only: registration and login are demonstrations, and information is stored temporarily in the browser with `localStorage`.

Person 2 can link these shared files in their pages:

```html
<link rel="stylesheet" href="css/main.css">
<script src="js/common.js"></script>
```

