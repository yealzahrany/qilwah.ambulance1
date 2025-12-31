#!/usr/bin/env python3
"""
Backend API Testing for Manager Role Support
Testing the new manager role access to dashboard and reports endpoints
"""

import requests
import json
from datetime import datetime, timedelta
import sys
import os

# Get backend URL from frontend .env
BACKEND_URL = "https://ambiman-fixes.preview.emergentagent.com/api"

class BackendTester:
    def __init__(self):
        self.base_url = BACKEND_URL
        self.admin_token = None
        self.manager_token = None
        self.driver_token = None
        self.case_entry_token = None
        self.test_results = []
        
    def log_result(self, test_name, success, message, details=None):
        """Log test result"""
        status = "✅ PASS" if success else "❌ FAIL"
        result = {
            "test": test_name,
            "status": status,
            "message": message,
            "details": details or {}
        }
        self.test_results.append(result)
        print(f"{status}: {test_name} - {message}")
        if details and not success:
            print(f"   Details: {details}")
    
    def login_user(self, email, password):
        """Login and get access token"""
        try:
            response = requests.post(f"{self.base_url}/auth/login", json={
                "login": email,
                "password": password
            })
            
            if response.status_code == 200:
                data = response.json()
                return data["access_token"], data["user"]
            else:
                print(f"Login failed for {email}: {response.status_code} - {response.text}")
                return None, None
        except Exception as e:
            print(f"Login error for {email}: {str(e)}")
            return None, None
    
    def create_manager_user(self):
        """Create a manager user for testing"""
        try:
            # First login as admin
            admin_token, admin_user = self.login_user("Yealzahrani@moh.gov.sa", "Yasser1407@")
            if not admin_token:
                return False
            
            # Create manager user
            manager_data = {
                "email": "manager.test@moh.gov.sa",
                "employee_number": "MGR001",
                "password": "Manager123@",
                "role": "manager",
                "name": "مدير النظام للاختبار",
                "phone": "0501234567"
            }
            
            headers = {"Authorization": f"Bearer {admin_token}"}
            response = requests.post(f"{self.base_url}/users/create", 
                                   json=manager_data, headers=headers)
            
            if response.status_code == 200:
                print("✅ Manager user created successfully")
                return True
            elif response.status_code == 400 and "already exists" in response.text:
                print("ℹ️ Manager user already exists")
                return True
            else:
                print(f"❌ Failed to create manager user: {response.status_code} - {response.text}")
                return False
                
        except Exception as e:
            print(f"❌ Error creating manager user: {str(e)}")
            return False
    
    def setup_test_users(self):
        """Setup all test users and get their tokens"""
        print("🔧 Setting up test users...")
        
        # Create manager user first
        if not self.create_manager_user():
            return False
        
        # Login as admin
        self.admin_token, admin_user = self.login_user("Yealzahrani@moh.gov.sa", "Yasser1407@")
        if not self.admin_token:
            print("❌ Failed to login as admin")
            return False
        print(f"✅ Admin login successful: {admin_user['name']}")
        
        # Login as manager
        self.manager_token, manager_user = self.login_user("manager.test@moh.gov.sa", "Manager123@")
        if not self.manager_token:
            print("❌ Failed to login as manager")
            return False
        print(f"✅ Manager login successful: {manager_user['name']}")
        
        # Try to find existing driver and case_entry users
        headers = {"Authorization": f"Bearer {self.admin_token}"}
        users_response = requests.get(f"{self.base_url}/users", headers=headers)
        
        if users_response.status_code == 200:
            users = users_response.json()
            
            # Find driver user
            driver_user = next((u for u in users if u["role"] == "driver"), None)
            if driver_user:
                # Try common password
                self.driver_token, _ = self.login_user(driver_user["email"], "Driver123@")
                if self.driver_token:
                    print(f"✅ Driver login successful: {driver_user['name']}")
            
            # Find case_entry user  
            case_entry_user = next((u for u in users if u["role"] == "case_entry"), None)
            if case_entry_user:
                # Try common password
                self.case_entry_token, _ = self.login_user(case_entry_user["email"], "CaseEntry123@")
                if self.case_entry_token:
                    print(f"✅ Case Entry login successful: {case_entry_user['name']}")
        
        return True
    
    def test_dashboard_stats_access(self):
        """Test dashboard stats access for different roles"""
        print("\n📊 Testing Dashboard Stats Access...")
        
        # Test manager access (should work)
        if self.manager_token:
            try:
                headers = {"Authorization": f"Bearer {self.manager_token}"}
                response = requests.get(f"{self.base_url}/dashboard/stats", headers=headers)
                
                if response.status_code == 200:
                    data = response.json()
                    self.log_result(
                        "Manager Dashboard Access", 
                        True, 
                        "Manager can access dashboard stats",
                        {"stats": data}
                    )
                else:
                    self.log_result(
                        "Manager Dashboard Access", 
                        False, 
                        f"Manager dashboard access failed: {response.status_code}",
                        {"response": response.text}
                    )
            except Exception as e:
                self.log_result("Manager Dashboard Access", False, f"Error: {str(e)}")
        
        # Test admin access (should still work)
        if self.admin_token:
            try:
                headers = {"Authorization": f"Bearer {self.admin_token}"}
                response = requests.get(f"{self.base_url}/dashboard/stats", headers=headers)
                
                if response.status_code == 200:
                    self.log_result("Admin Dashboard Access", True, "Admin can still access dashboard stats")
                else:
                    self.log_result("Admin Dashboard Access", False, f"Admin dashboard access failed: {response.status_code}")
            except Exception as e:
                self.log_result("Admin Dashboard Access", False, f"Error: {str(e)}")
        
        # Test driver access (should fail with 403)
        if self.driver_token:
            try:
                headers = {"Authorization": f"Bearer {self.driver_token}"}
                response = requests.get(f"{self.base_url}/dashboard/stats", headers=headers)
                
                if response.status_code == 403:
                    self.log_result("Driver Dashboard Access", True, "Driver correctly denied access (403)")
                else:
                    self.log_result("Driver Dashboard Access", False, f"Driver should get 403, got: {response.status_code}")
            except Exception as e:
                self.log_result("Driver Dashboard Access", False, f"Error: {str(e)}")
        
        # Test case_entry access (should fail with 403)
        if self.case_entry_token:
            try:
                headers = {"Authorization": f"Bearer {self.case_entry_token}"}
                response = requests.get(f"{self.base_url}/dashboard/stats", headers=headers)
                
                if response.status_code == 403:
                    self.log_result("Case Entry Dashboard Access", True, "Case Entry correctly denied access (403)")
                else:
                    self.log_result("Case Entry Dashboard Access", False, f"Case Entry should get 403, got: {response.status_code}")
            except Exception as e:
                self.log_result("Case Entry Dashboard Access", False, f"Error: {str(e)}")
    
    def get_test_ambulance_id(self):
        """Get an ambulance ID for testing reports"""
        try:
            headers = {"Authorization": f"Bearer {self.admin_token}"}
            response = requests.get(f"{self.base_url}/ambulances", headers=headers)
            
            if response.status_code == 200:
                ambulances = response.json()
                if ambulances:
                    return ambulances[0]["id"]
            return None
        except:
            return None
    
    def test_reports_access(self):
        """Test reports endpoints access for manager role"""
        print("\n📋 Testing Reports Access...")
        
        # Get test data
        ambulance_id = self.get_test_ambulance_id()
        date_from = "2024-01-01"
        date_to = "2024-12-31"
        
        if not ambulance_id:
            print("⚠️ No ambulances found, creating test data...")
            # Create a test ambulance
            if self.admin_token:
                ambulance_data = {
                    "vehicle_number": "TEST-001",
                    "model": "Toyota Hiace",
                    "year": 2023,
                    "status": "active"
                }
                headers = {"Authorization": f"Bearer {self.admin_token}"}
                response = requests.post(f"{self.base_url}/ambulances", json=ambulance_data, headers=headers)
                if response.status_code == 200:
                    ambulance_id = response.json()["id"]
                    print(f"✅ Created test ambulance: {ambulance_id}")
        
        # Test daily checks report
        if self.manager_token and ambulance_id:
            try:
                headers = {"Authorization": f"Bearer {self.manager_token}"}
                params = {
                    "ambulance_id": ambulance_id,
                    "date_from": date_from,
                    "date_to": date_to
                }
                response = requests.get(f"{self.base_url}/reports/daily-checks", 
                                      headers=headers, params=params)
                
                if response.status_code == 200:
                    self.log_result("Manager Daily Checks Report", True, "Manager can access daily checks report")
                elif response.status_code == 404:
                    self.log_result("Manager Daily Checks Report", True, "Manager can access endpoint (no data found is OK)")
                else:
                    self.log_result("Manager Daily Checks Report", False, f"Failed: {response.status_code}")
            except Exception as e:
                self.log_result("Manager Daily Checks Report", False, f"Error: {str(e)}")
        
        # Test trips report
        if self.manager_token:
            try:
                headers = {"Authorization": f"Bearer {self.manager_token}"}
                params = {"date_from": date_from, "date_to": date_to}
                response = requests.get(f"{self.base_url}/reports/trips", 
                                      headers=headers, params=params)
                
                if response.status_code == 200:
                    self.log_result("Manager Trips Report", True, "Manager can access trips report")
                else:
                    self.log_result("Manager Trips Report", False, f"Failed: {response.status_code}")
            except Exception as e:
                self.log_result("Manager Trips Report", False, f"Error: {str(e)}")
        
        # Test maintenance report
        if self.manager_token:
            try:
                headers = {"Authorization": f"Bearer {self.manager_token}"}
                params = {"date_from": date_from, "date_to": date_to}
                response = requests.get(f"{self.base_url}/reports/maintenance", 
                                      headers=headers, params=params)
                
                if response.status_code == 200:
                    self.log_result("Manager Maintenance Report", True, "Manager can access maintenance report")
                else:
                    self.log_result("Manager Maintenance Report", False, f"Failed: {response.status_code}")
            except Exception as e:
                self.log_result("Manager Maintenance Report", False, f"Error: {str(e)}")
        
        # Test that driver cannot access reports (should get 403)
        if self.driver_token:
            try:
                headers = {"Authorization": f"Bearer {self.driver_token}"}
                params = {"date_from": date_from, "date_to": date_to}
                response = requests.get(f"{self.base_url}/reports/trips", 
                                      headers=headers, params=params)
                
                if response.status_code == 403:
                    self.log_result("Driver Reports Access", True, "Driver correctly denied access to reports (403)")
                else:
                    self.log_result("Driver Reports Access", False, f"Driver should get 403, got: {response.status_code}")
            except Exception as e:
                self.log_result("Driver Reports Access", False, f"Error: {str(e)}")
    
    def run_all_tests(self):
        """Run all tests"""
        print("🚀 Starting Backend API Tests for Manager Role Support")
        print("=" * 60)
        
        # Setup
        if not self.setup_test_users():
            print("❌ Failed to setup test users")
            return False
        
        # Run tests
        self.test_dashboard_stats_access()
        self.test_reports_access()
        
        # Summary
        print("\n" + "=" * 60)
        print("📋 TEST SUMMARY")
        print("=" * 60)
        
        passed = sum(1 for r in self.test_results if "✅ PASS" in r["status"])
        failed = sum(1 for r in self.test_results if "❌ FAIL" in r["status"])
        
        print(f"Total Tests: {len(self.test_results)}")
        print(f"Passed: {passed}")
        print(f"Failed: {failed}")
        
        if failed > 0:
            print("\n❌ FAILED TESTS:")
            for result in self.test_results:
                if "❌ FAIL" in result["status"]:
                    print(f"  - {result['test']}: {result['message']}")
        
        print("\n✅ ALL TESTS COMPLETED")
        return failed == 0

if __name__ == "__main__":
    tester = BackendTester()
    success = tester.run_all_tests()
    sys.exit(0 if success else 1)