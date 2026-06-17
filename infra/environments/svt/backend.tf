terraform {
  required_version = ">= 1.7"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.110"
    }
  }

  backend "azurerm" {
    resource_group_name  = "AZ-RG-TFSTATE-KONNEXA-SVT"
    storage_account_name = "aztfstknxsvt"
    container_name       = "tfstate"
    key                  = "konnexa.tfstate"
  }
}

provider "azurerm" {
  subscription_id = "f12dd743-3f61-4bdd-89ba-b8fc163af107"
  features {}
}
