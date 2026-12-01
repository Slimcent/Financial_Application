class AppConstants:
    StaffRoleId = 2
    CustomerRoleId = 1
    AdminRoleId = 3
    SuperAdminRoleId = 4
    CustomerUserTypeId = 1
    StaffUserTypeId = 2
    SavingsAccountTypeId = 1
    CurrentAccountTypeId = 2
    SavingsAccountNumber = "6"
    CurrentAccountNumber = "0"
    OtherAccountNumber = "3"
    DatabasePortNumber = 3306
    DepositTransactionTypeId = 1
    TransferTransactionTypeId = 2
    WithdrawalTransactionTypeId = 3
    CreditTransactionModeId = 1
    DebitTransactionModeId = 2
    PendingTransactionStatusId = 1
    CompletedTransactionStatusId = 2
    FailedTransactionStatusId = 3
    # The roles a user of each user type can have: a customer has the customer role, a staff member the staff,
    # admin or super admin role.
    UserTypeRoleIds = {
        CustomerUserTypeId: (CustomerRoleId,),
        StaffUserTypeId: (StaffRoleId, AdminRoleId, SuperAdminRoleId),
    }
