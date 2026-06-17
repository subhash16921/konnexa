terraform {
  required_version = ">= 1.7"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.110"
    }
  }

  backend "azurerm" {
    resource_group_name  = "AZ-RG-TFSTATE-KONNEXA-PRD"
    storage_account_name = "aztfstknxprd"
    container_name       = "tfstate"
    key                  = "konnexa.tfstate"
  }
}

provider "azurerm" {
  subscription_id = "88dfa5ae-acc2-4a89-be06-5040ea3d0cb5"
  features {}
}
