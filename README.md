# EyeWatt

### Household Electricity Consumption Estimation and Prediction System

## About the Project

EyeWatt is a web-based system developed to help South African households estimate their electricity consumption and costs. The system also provides predictions of future electricity usage to help households better understand and manage their electricity consumption.

The project was developed to address the challenges households face when trying to keep track of their electricity usage and anticipate monthly electricity expenses.

## Features

- Household registration and setup.
- Guest mode for users who want to explore the system.
- Electricity consumption estimation based on household appliances and usage patterns.
- Electricity cost calculations using municipal electricity tariffs.
- Weekly electricity usage tracking.
- Next-month electricity consumption predictions.
- Dashboard displaying electricity usage and cost information.
- Energy-saving recommendations.
- Support for prepaid and monthly electricity users.

## Technologies Used

- Python
- Flask
- SQLite
- HTML
- CSS
- JavaScript
- Scikit-learn

## Machine Learning

The system uses Linear Regression to predict a household's next-month electricity consumption.

The model uses individual household usage information, including recorded weekly estimates and actual consumption readings where available, to identify usage patterns and estimate future electricity consumption in kilowatt-hours (kWh).

## How the System Works

Users provide information about their household and electricity usage. EyeWatt uses this information to estimate electricity consumption and calculate the associated costs.

As users continue recording their electricity usage, the system can use the available historical information to generate predictions for the following month.

The system also provides recommendations to help users become more aware of their electricity consumption.

## Project Purpose

The main aim of EyeWatt is to make electricity consumption easier for South African households to understand and manage. By combining web development, data processing and machine learning, the project demonstrates how technology can be used to address everyday problems.

## Team Contributions

EyeWatt was developed collaboratively by Group 8, with each team member contributing to different areas of the application.

**Busisiwe **
- Contributed to frontend development, working on approximately half of the application's user interface.
- Researched municipal electricity tariffs and provided the relevant information and calculations to support backend implementation.
- Assisted with machine learning graph visualisations and resolved issues affecting their functionality.
- Participated in application testing, debugging and fixing issues across different parts of the system.

**Matthew**
- Handled backend development and implemented application functionality.
- Worked on the machine learning component, including the Linear Regression prediction functionality.
- Developed backend calculation logic, including electricity consumption and cost calculations.

**Simbarashe-del**
- Contributed to frontend development, working on the other half of the application's user interface.
- Implemented and improved frontend components to support the system's functionality.
- Worked on connecting different interface components and ensuring a consistent user experience.
- Participated in application testing and debugging.

**Khayelihl**
- Worked on the SQL and database components of the application.
- Contributed to database development and the management of application data.

  **Tshegofatso Sema**
- Worked on the authentication component of the application.
- Contributed to implementing user authentication functionality, supporting account access and security within the system.

Application testing was a shared responsibility among the team members, excluding the database-specific contribution.

## Acknowledgements

We would like to acknowledge our project supervisor, Mr Dominic Bukasa, for his guidance and support throughout the development of EyeWatt.

## Project Information

**Project Name:** EyeWatt

**Project Group:** Group 8

**Qualification:** Bachelor of Science in Information Technology

**Project Type:** Final-Year Group Project

**Project Status:** Academic project
