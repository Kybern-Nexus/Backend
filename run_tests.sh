#!/bin/bash

# MartsPlaza Backend Test Runner
# This script runs tests with coverage - same as CI pipeline

echo "🚀 MartsPlaza Backend Test Runner"
echo "================================="

# Check if virtual environment is activated
if [[ "$VIRTUAL_ENV" == "" ]]; then
    echo "❌ Virtual environment not activated!"
    echo "💡 Run: source venv/bin/activate"
    exit 1
fi

# Check if dependencies are installed
echo "📦 Checking dependencies..."
if ! python -c "import pytest_cov" 2>/dev/null; then
    echo "📦 Installing test dependencies..."
    pip install pytest-cov coverage-badge
fi

# Run tests with coverage using test environment
echo "🧪 Running tests with coverage..."
echo ""
python test_env.py api/v1/tests/ -v --tb=short

# Check if tests passed
if [ $? -eq 0 ]; then
    echo ""
    echo "✅ All tests passed!"
    echo "📊 Coverage reports generated:"
    echo "   - Terminal: Coverage shown above"
    echo "   - XML: coverage.xml" 
    echo "   - HTML: htmlcov/index.html"
    
    # Generate coverage badge
    echo "🏆 Generating coverage badge..."
    coverage-badge -o coverage.svg -f
    echo "   - Badge: coverage.svg"
    
    echo ""
    echo "🎉 Ready for CI/CD pipeline!"
else
    echo ""
    echo "❌ Tests failed or coverage below threshold!"
    echo "💡 Check the output above for details"
    exit 1
fi
