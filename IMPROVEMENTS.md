# Project Improvement Suggestions

This document outlines a list of suggestions for improving the Martsplaza Backend project.

## 1. Refactor Role-Based Access Control (RBAC)

Based on the clarification that merchants can also be buyers, the RBAC implementation needs to be refactored. The `is_buyer` dependency should be updated to allow both `buyer` and `merchant` roles. This will ensure that merchants can perform all the actions that buyers can.

## 2. Standardize Error Handling

Continue to replace generic `HTTPException` with custom exceptions throughout the application. This will provide more meaningful and consistent error messages to the client. The custom exception classes are defined in `api/v1/utils/exceptions.py`.

## 3. Reduce Code Duplication

Refactor the code to reduce duplication, especially in the manager classes. For example, the logic for fetching the current user is repeated in multiple methods. Create helper functions to encapsulate common logic and reuse them in other methods.

## 4. Improve Social Auth Profile Completion

Re-evaluate the logic for completing social auth profiles. If the user is authenticating with a social provider, they may not need a password. Simplify the process by removing the password field from the `CompleteProfileData` schema.

## 5. Enhance API Documentation

Add more detailed descriptions and examples to the API documentation. This will make it easier for developers to use the API. Use the `description` and `summary` parameters in the FastAPI endpoint decorators to add more context to the documentation.

## 6. Implement a more robust testing suite

Add more tests to the testing suite to ensure that the application is working correctly. The testing suite should cover all the features of the application, including the edge cases.
